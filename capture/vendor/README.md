# Чужой код в vendor/

Скопирован в репозиторий, чтобы сборка не зависела от чужих форков и открытых PR.

## auto-artifactarium

- Откуда: https://github.com/konkers/auto-artifactarium, коммит `7dafbf0` («Update for 7.2»), MIT.
- Поверх наложен PR [konkers/auto-artifactarium#4](https://github.com/konkers/auto-artifactarium/pull/4)
  (коммит `74efd65`): декодер Oodle Network для сжатых ответов сервера. Без него на части серверов
  с версии 7.1 ничего не расшифровывается (irminsul#160).
- Своя правка: `kcp` берётся из `../kcp`, а не из git.
- Своя правка: если ключ сессии не подобрался за три попытки, `GameSniffer` больше не пробует до следующего
  входа, а `key_search_failed()` говорит об этом помощнику. Upstream пробует на каждом пакете, по 0,2 с
  на попытку, и захват безнадёжно отстаёт от игры.
- Внутри лежат ключи игры: RSA в `keys/*.pem` (как в upstream).

Обновление: возьмите новый коммит upstream, наложите те же изменения и прогоните
`cargo test --release --locked -p vesper-capture -p auto-artifactarium`.
id команд в `src/lib.rs` Vesper не использует, их можно не трогать.

## kcp

- Откуда: https://github.com/hashblen/mhy-kcp, коммит `1acf4ba`, MIT. Без изменений.
