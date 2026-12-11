//! Parse network packets transmitted between the game and the server
//!
//! Packets are built up in following layers depending on the purpose of the packet:
//!
//! - Packets for connection management ([`GamePacket::Connection`])
//!     - **Ethernet/IP/UDP**, handled using [`etherparse`]
//!     - **[`ConnectionPacket`]**, containing events for connection establishment/disconnection
//! - Packets for game commands ([`GamePacket::Commands`])
//!     - **Ethernet/IP/UDP**, handled using [`etherparse`]
//!     - **KCP**, handled using [`kcp`]
//!         - The KCP header contains an extra field that needs to be removed
//!           to be compatible with the regular KCP protocol
//!     - **[`GameCommand`]**, encrypted using XOR
//!     - **Protobuf**, payload, needs to be parsed into using the types generated in [`gen::proto`]
//!
//! [`GameCommand`]s are encrypted using an XOR-key.
//! One of the first packets sent is a request for a new key from a seed.
//! That key is used for the rest of the packets.
//! This means the recording for packets needs to start before the game starts (train hyperdrive).
//!
//! ## Example
//! ```
//! use auto_artifactarium::{GamePacket, GameSniffer, ConnectionPacket};
//!
//! let packets: Vec<Vec<u8>> = vec![/**/];
//!
//! let mut sniffer = GameSniffer::new();
//! for packet in packets {
//!     match sniffer.receive_packet(packet) {
//!         Some(GamePacket::Connection(ConnectionPacket::Disconnected)) => {
//!             println!("Disconnected!");
//!             break;
//!         }
//!         Some(GamePacket::Commands(commands)) => {
//!             for command in commands {
//!                 println!("{:?}", command);
//!             }
//!         }
//!         _ => {}
//!     }
//! }
//! ```
//!

use std::collections::HashMap;
use std::fmt;
use std::fmt::Write;

use base64::Engine;
use base64::prelude::BASE64_STANDARD;
use protobuf::Message;
use rsa::{RsaPrivateKey, pkcs1::DecodeRsaPrivateKey};
use tracing::{debug, error, info, info_span, instrument, trace, warn};

use crate::connection::parse_connection_packet;
use crate::crypto::{bruteforce, decrypt_command, lookup_initial_key};
// use crate::gen::protos::GetPlayerTokenRsp;
use crate::Key::Dispatch;
use crate::r#gen::protos::PacketHead;
use crate::kcp::KcpSniffer;
pub use crate::unk_util::Achievement;
pub use crate::unk_util::{
    matches_achievement_all_data_notify, matches_avatars_all_data_notify,
    matches_get_player_token_rsp, matches_items_all_data_notify,
};

fn bytes_as_hex(bytes: &[u8]) -> String {
    bytes.iter().fold(String::new(), |mut output, b| {
        let _ = write!(output, "{b:02x}");
        output
    })
}

// pub mod command_id;
pub mod r#gen;

mod connection;
mod crypto;
mod cs_rand;
mod kcp;
pub mod oodle;
mod unk_util;

const PORTS: [u16; 2] = [22101, 22102];

/// How many failed session key searches one login gets. A search takes ~0.2 s (3000 send
/// times x 5 numbers of the generator), and once the seeds from the login do not lead to the
/// key, every later packet fails the same way: searching on each of them eats a core and the
/// capture falls behind. A couple of extra tries cover a stray packet of the old connection.
const KEY_SEARCH_TRIES: u32 = 3;

/// Top-level packet sent by the game
pub enum GamePacket {
    Connection(ConnectionPacket),
    Commands(Vec<GameCommand>),
}

/// Packet for connection management
pub enum ConnectionPacket {
    HandshakeRequested,
    Disconnected,
    HandshakeEstablished,
    SegmentData(PacketDirection, Vec<u8>),
}

#[repr(u16)]
enum CommandId {
    AvatarDataNotify =  20143,
    PlayerStoreNotify = 20892,
}

/// Game command header.
///
/// Contains the type of the command in `command_id`
/// and the data encoded in protobuf in `proto_data`
///
/// ## Bit Layout
/// | Bit indices     |  Type |  Name |
/// | - | - | - |
/// |   0..2      |  `u16`  |  Header (magic constant) |
/// |   2..4      |  `u16`  |  command_id |
/// |   4..6      |  `u16`  |  header_len (unsure) |
/// |   6..10     |  `u32`  |  data_len |
/// |  10..10+data_len |  variable  |  proto_data |
/// | data_len..data_len+2  |  `u16`  |  Tail (magic constant) |
#[derive(Clone)]
pub struct GameCommand {
    pub command_id: u16,
    #[allow(unused)]
    pub header_len: u16,
    #[allow(unused)]
    pub data_len: u32,
    pub proto_data: Vec<u8>,
}

impl GameCommand {
    const HEADER_LEN: usize = 10;
    const TAIL_LEN: usize = 2;

    #[instrument(skip(bytes), fields(len = bytes.len()))]
    pub fn try_new(bytes: Vec<u8>) -> Option<Self> {
        let header_overhead = Self::HEADER_LEN + Self::TAIL_LEN;
        if bytes.len() < header_overhead {
            warn!(len = bytes.len(), "game command header incomplete");
            return None;
        }

        if bytes[0] != 0x45
            || bytes[1] != 0x67
            || bytes[bytes.len() - 2] != 0x89
            || bytes[bytes.len() - 1] != 0xAB
        {
            error!("Didn't get magic in try_new!");
            return None;
        }

        // skip header magic const
        let command_id = u16::from_be_bytes(bytes[2..4].try_into().unwrap());
        let header_len = u16::from_be_bytes(bytes[4..6].try_into().unwrap());
        let data_len = u32::from_be_bytes(bytes[6..10].try_into().unwrap());

        let data = bytes[10..10 + data_len as usize + header_len as usize].to_vec();
        Some(GameCommand {
            command_id,
            header_len,
            data_len,
            proto_data: data,
        })
    }

    pub fn parse_proto<T: protobuf::Message>(&self) -> protobuf::Result<T> {
        T::parse_from_bytes(&self.proto_data)
    }

    pub fn is_avatar_data_notify(&self) -> bool {
        self.command_id == CommandId::AvatarDataNotify as u16
    }

    pub fn is_player_store_notify(&self) -> bool {
        self.command_id == CommandId::PlayerStoreNotify as u16
    }
}

impl fmt::Debug for GameCommand {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("GameCommand")
            .field("command_id", &self.command_id)
            .field("header_len", &self.header_len)
            .field("data_len", &self.data_len)
            .finish()
    }
}

#[derive(Debug, Clone, Copy, Hash, PartialEq, Eq)]
pub enum PacketDirection {
    Sent,
    Received,
}

pub enum Key {
    Dispatch(Vec<u8>),
    Session(Vec<u8>),
}

#[derive(Default)]
pub struct GameSniffer {
    sent_kcp: Option<KcpSniffer>,
    recv_kcp: Option<KcpSniffer>,
    client_seed: Option<u64>,
    key: Option<Key>,
    initial_keys: HashMap<u16, Vec<u8>>,
    rsa_keys: Vec<RsaPrivateKey>,
    sent_time: Option<u64>,
    possible_seeds: Vec<u64>,
    /// Failed session key searches since the last login, see [`KEY_SEARCH_TRIES`].
    key_search_failures: u32,
    /// One Oodle Network stream per direction; reset on a new handshake.
    decompressors: HashMap<PacketDirection, Option<oodle::TcpDecoder>>,
}

impl GameSniffer {
    pub fn new() -> Self {
        let pem_data_4 = include_str!("../keys/private_key_4.pem");
        let pem_data_5 = include_str!("../keys/private_key_5.pem");

        let rsa_4 = RsaPrivateKey::from_pkcs1_pem(pem_data_4);
        let rsa_5 = RsaPrivateKey::from_pkcs1_pem(pem_data_5);

        GameSniffer {
            rsa_keys: vec![rsa_4, rsa_5]
                .iter()
                .filter_map(|rsa_key| rsa_key.clone().ok())
                .collect(),
            ..Default::default()
        }
    }

    pub fn set_initial_keys(mut self, initial_keys: HashMap<u16, Vec<u8>>) -> Self {
        self.initial_keys = initial_keys;
        self
    }

    #[instrument(skip_all, fields(len = bytes.len()))]
    pub fn receive_packet(&mut self, bytes: Vec<u8>) -> Option<GamePacket> {
        let packet = parse_connection_packet(&PORTS, bytes)?;
        match packet {
            ConnectionPacket::HandshakeRequested => {
                info!("handshake requested, resetting state");
                self.reset_connection();
                Some(GamePacket::Connection(packet))
            }
            ConnectionPacket::HandshakeEstablished | ConnectionPacket::Disconnected => {
                Some(GamePacket::Connection(packet))
            }

            ConnectionPacket::SegmentData(direction, kcp_seg) => {
                let commands = self.receive_kcp_segment(direction, &kcp_seg);
                match commands {
                    Some(commands) => Some(GamePacket::Commands(commands)),
                    None => Some(GamePacket::Connection(ConnectionPacket::SegmentData(
                        direction, kcp_seg,
                    ))),
                }
            }
        }
    }

    fn reset_connection(&mut self) {
        self.recv_kcp = None;
        self.sent_kcp = None;
        self.key = None;
        self.key_search_failures = 0;
        self.decompressors.clear();
    }

    /// The session key search for this login gave up: the seeds from the login lead to no
    /// send time near it. Usually the capture missed the first login since the game was
    /// launched, and only a restart of the game helps. Cleared by the next handshake.
    pub fn key_search_failed(&self) -> bool {
        self.key_search_failures >= KEY_SEARCH_TRIES
    }

    fn receive_kcp_segment(
        &mut self,
        direction: PacketDirection,
        kcp_seg: &[u8],
    ) -> Option<Vec<GameCommand>> {
        let kcp = match direction {
            PacketDirection::Sent => &mut self.sent_kcp,
            PacketDirection::Received => &mut self.recv_kcp,
        };

        if kcp.is_none() {
            let new_kcp = KcpSniffer::try_new(kcp_seg)?;
            *kcp = Some(new_kcp);
        }

        if let Some(kcp) = kcp {
            let commands = kcp
                .receive_segments(kcp_seg)
                .into_iter()
                .filter_map(|data| self.receive_command(direction, data))
                .collect();

            return Some(commands);
        }

        None
    }

    #[instrument(skip_all, fields(len = data.len()))]
    fn receive_command(
        &mut self,
        direction: PacketDirection,
        mut data: Vec<u8>,
    ) -> Option<GameCommand> {
        let key_r = match &self.key {
            None => {
                let key = lookup_initial_key(&self.initial_keys, &data);
                match key {
                    Some(key) => {
                        self.key = Some(Dispatch(key));
                        self.key.as_ref().unwrap()
                    }
                    None => {
                        error!("No dispatch key found");
                        return None;
                    }
                }
            }
            Some(Dispatch(k)) => {
                let mut test = data.clone();
                decrypt_command(k, &mut test);

                if test[0] == 0x45
                    && test[1] == 0x67
                    && test[test.len() - 2] == 0x89
                    && test[test.len() - 1] == 0xAB
                {
                    self.key.as_ref().unwrap()
                } else if self.key_search_failed() {
                    trace!("session key search gave up for this login");
                    return None;
                } else {
                    let mut discovered_key: Option<&Key> = None;
                    for &seed in &self.possible_seeds {
                        // First try with a retained client seed.
                        if let Some(client_seed) = self.client_seed
                            && let Some((client_seed, key)) =
                                bruteforce(client_seed, seed, data.clone())
                        {
                            self.client_seed = Some(client_seed);
                            self.key = Some(Key::Session(key));
                            discovered_key = self.key.as_ref();
                            break;
                        }

                        // If that fails, try with a client seed generated from the packet's
                        // `sent_time`
                        if let Some((client_seed, key)) =
                            bruteforce(self.sent_time.unwrap(), seed, data.clone())
                        {
                            self.client_seed = Some(client_seed);
                            self.key = Some(Key::Session(key));
                            discovered_key = self.key.as_ref();
                            break;
                        }
                    }

                    match discovered_key {
                        Some(key) => key,
                        None => {
                            error!("Couldn't bruteforce from deduced keys");
                            if !self.possible_seeds.is_empty() {
                                self.key_search_failures += 1;
                                if self.key_search_failed() {
                                    warn!("giving up on the session key until the next login");
                                }
                            }
                            return None;
                        }
                    }
                }
            }
            Some(Key::Session(k)) => {
                let mut test = data.clone();
                decrypt_command(k, &mut test);

                if test[0] == 0x45 && test[1] == 0x67 {
                    //|| test[test.len() - 2] == 0x89 && test[test.len() - 1] == 0xAB
                    self.key.as_ref().unwrap()
                } else {
                    warn!("Invalidated session key");
                    self.key = None;
                    error!("Session key dead, relaunch game");
                    return None;
                }
            }
        };

        let key = match key_r {
            Dispatch(k) | Key::Session(k) => k,
        };

        decrypt_command(key, &mut data);

        let mut command = GameCommand::try_new(data)?;
        if !self.decompress(direction, &mut command) {
            return None;
        }

        let span = info_span!("command", ?command);
        let _enter = span.enter();

        info!("received");
        trace!(data = BASE64_STANDARD.encode(&command.proto_data), "data");

        // if !matches!(
        //     command.command_id,
        //     command_id::GET_PLAYER_TOKEN_RSP | command_id::ACHIEVEMENT_ALL_DATA_NOTIFY
        // ) {
        //     return None;
        // }

        if let Some(Dispatch(_)) = self.key {
            if let Some(possible_seeds) =
                matches_get_player_token_rsp(command.proto_data.clone(), self.rsa_keys.clone())
            {
                self.possible_seeds = possible_seeds;
                self.key_search_failures = 0;
                info!(?self.possible_seeds, "setting new possible session seeds");
                let header_command = command.parse_proto::<PacketHead>().unwrap();
                self.sent_time = Some(header_command.sent_ms);
                info!(?self.sent_time, "setting new send time");
            }
        }

        Some(command)
    }
}

pub fn matches_achievement_packet(game_command: &GameCommand) -> Option<Vec<Achievement>> {
    return matches_achievement_all_data_notify(game_command.proto_data.clone());
}

pub fn matches_item_packet(game_command: &GameCommand) -> Option<Vec<r#gen::protos::Item>> {
    if !game_command.is_player_store_notify() {
        return None;
    }

    return matches_items_all_data_notify(&game_command.proto_data);
}

pub fn matches_avatar_packet(game_command: &GameCommand) -> Option<Vec<r#gen::protos::AvatarInfo>> {
    if !game_command.is_avatar_data_notify() {
        return None;
    }

    return matches_avatars_all_data_notify(&game_command.proto_data);
}

/// `PacketHead` field the server sets on a compressed message: the body's
/// length once decompressed. Not in the protos, so it is read from the
/// header's unknown fields.
const COMPRESSED_LEN_FIELD: u32 = 8;

/// The decompressed length a command's header declares, if it was sent compressed.
fn compressed_len(command: &GameCommand) -> Option<usize> {
    let header_len = command.header_len as usize;
    let header = PacketHead::parse_from_bytes(command.proto_data.get(..header_len)?).ok()?;
    match header.unknown_fields().get(COMPRESSED_LEN_FIELD)? {
        protobuf::UnknownValueRef::Varint(declared) => {
            Some(usize::try_from(declared).unwrap_or(usize::MAX))
        }
        _ => None,
    }
}

impl GameSniffer {
    /// Decompress `command`'s body in place if its header says it was sent
    /// compressed (Oodle Network 1, TCP mode). Every flagged message of one
    /// direction feeds the same adaptive model, so they must be decoded in
    /// order; after a failure that direction is skipped until the next
    /// handshake. Returns `false` when the command must be dropped.
    fn decompress(&mut self, direction: PacketDirection, command: &mut GameCommand) -> bool {
        let Some(raw_len) = compressed_len(command) else {
            return true;
        };
        let slot = self
            .decompressors
            .entry(direction)
            .or_insert_with(|| Some(oodle::TcpDecoder::new()));
        let Some(decoder) = slot.as_mut() else {
            return false;
        };
        let header_len = command.header_len as usize;
        match decoder.decode(&command.proto_data[header_len..], raw_len) {
            Ok(raw) => {
                debug!(
                    command_id = command.command_id,
                    sent = command.proto_data.len() - header_len,
                    decompressed = raw.len(),
                    "decompressed"
                );
                command.proto_data.truncate(header_len);
                command.proto_data.extend_from_slice(&raw);
                command.data_len = raw.len() as u32;
                true
            }
            Err(error) => {
                *slot = None;
                warn!(?direction, command_id = command.command_id, decompressed = raw_len, %error,
                    "compressed message did not decode; skipping later compressed messages until the next handshake");
                false
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::cs_rand::Random;

    const SERVER_SEED: u64 = 0x1234_5678_9abc_def0;
    const SENT_TIME: u64 = 1_765_400_000_000;

    /// The key the game derives after this login: the client seed is the first number
    /// of a generator seeded with the send time.
    fn session_key() -> Vec<u8> {
        let client_seed = Random::seeded(SENT_TIME as i64 as i32).next_safe_uint64();
        crypto::new_key_from_seed(client_seed ^ SERVER_SEED)
    }

    /// A command as it goes over the wire, encrypted with `key`.
    fn encrypted_command(key: &[u8]) -> Vec<u8> {
        let header = [0x08, 0x01]; // PacketHead { packet_id: 1 }
        let body = [0x08, 0x2a];
        let mut data = vec![0x45, 0x67];
        data.extend_from_slice(&1234u16.to_be_bytes());
        data.extend_from_slice(&(header.len() as u16).to_be_bytes());
        data.extend_from_slice(&(body.len() as u32).to_be_bytes());
        data.extend_from_slice(&header);
        data.extend_from_slice(&body);
        data.extend_from_slice(&[0x89, 0xab]);
        decrypt_command(key, &mut data); // XOR both ways
        data
    }

    /// Right after GetPlayerTokenRsp: the seeds are known, the session key is not yet.
    fn after_login(sniffer: &mut GameSniffer) {
        sniffer.key = Some(Dispatch(vec![0x5a; 16]));
        sniffer.possible_seeds = vec![SERVER_SEED];
        sniffer.sent_time = Some(SENT_TIME);
    }

    #[test]
    fn finds_the_session_key_after_login() {
        let mut sniffer = GameSniffer::default();
        after_login(&mut sniffer);
        let command = sniffer.receive_command(PacketDirection::Received, encrypted_command(&session_key()));
        assert_eq!(command.map(|c| c.command_id), Some(1234));
        assert!(matches!(sniffer.key, Some(Key::Session(_))));
        assert!(!sniffer.key_search_failed());
    }

    #[test]
    fn stops_searching_after_failures_until_the_next_login() {
        let mut sniffer = GameSniffer::default();
        after_login(&mut sniffer);
        let garbage = vec![0x13; 64];
        for _ in 0..KEY_SEARCH_TRIES {
            assert!(sniffer.receive_command(PacketDirection::Received, garbage.clone()).is_none());
        }
        assert!(sniffer.key_search_failed());

        // a search would find the key for this packet, but the sniffer no longer tries
        let good = encrypted_command(&session_key());
        assert!(sniffer.receive_command(PacketDirection::Received, good.clone()).is_none());
        assert!(matches!(sniffer.key, Some(Dispatch(_))));

        // the next login starts over
        sniffer.reset_connection();
        assert!(!sniffer.key_search_failed());
        after_login(&mut sniffer);
        assert!(sniffer.receive_command(PacketDirection::Received, good).is_some());
    }
}
