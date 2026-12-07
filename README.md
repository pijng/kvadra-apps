# kvadra-apps

Приложения Kvadra для квадратного 480×480 AMOLED-гаджета (Waveshare ESP32-S3-Touch-AMOLED-2.16):
исходники, сборка пакетов `.kapp`, подпись и каталог магазина. Дизайн магазина — `docs/STORE.md`
в репозитории прошивки.

- `apps/<id>/` — приложение: `app.json`, `*.c` и, если есть, `icon.bin` / `icon.rgb`; `id` в манифесте
  обязан совпадать с именем папки. Приложение — обычный код против `os.h` / `ui_kit.h`, как встроенные.
- `sdk/` — вендорная копия SDK прошивки (`sdk/include/*.h` вместе с `os.h`, `ui_kit.h`, плюс
  `sdk/kvadra_app.c`): CI собирает приложения без прошивки. Копия обновляется
  `tools/sync-sdk.sh [путь к waveshare]` (по умолчанию `../waveshare`) и коммитится.
- `tools/build_apps.py` — собирает каждое `apps/<id>/` zig'ом (`wasm32-wasi`, reactor), сверяет
  импорты со списком системных вызовов прошивки, пакует STORED-ZIP (`app.json`, `app.wasm`, иконки,
  `sha256.txt`) и подписывает; `--catalog` переписывает `catalog/index.json`.
- `tools/sign_app.py` — подпись пакета и `--verify`: ECDSA P-256, DER, SHA-256 от `app.json` +
  `app.wasm`. Это единственное отличие от `docs/STORE.md` (там Ed25519): прошивка уже проверяет
  P-256 в OTA (`os/ota.c`, `mbedtls_pk_verify`), второй криптопуть не нужен.
- `catalog/index.json` — каталог для платы, отдаётся как
  `https://raw.githubusercontent.com/<owner>/kvadra-apps/main/catalog/index.json`; CI коммитит его
  в `main` при каждом релизе. Сами пакеты — в GitHub Releases (`<id>-vX.Y.Z`).
- `catalog/icons/<id>.rgb` — иконка приложения (KVCI, RGB565), копируется из `apps/<id>/icon.rgb`
  при сборке с `--catalog`; ссылка на неё есть в записи `icon_url`, и плата показывает иконку в
  магазине ещё до установки приложения.

## Новое приложение

1. `cp -r apps/sample apps/weather` (или с нуля: `main.c`, `app.json` — `id`, `name`, `version`,
   `api: 2`, `color`, `summary`, `permissions`, при желании `icon`).
2. Собрать: `python3 tools/build_apps.py --catalog` (нужны zig 0.14.0, python3, openssl и
   `keys/store_private.pem`).
3. Проверить подпись: `python3 tools/sign_app.py dist/weather.kapp --verify`.

## Релиз

```bash
git tag weather-v1.2.0 && git push origin weather-v1.2.0
```

Workflow (`.github/workflows/release.yml`) проверяет, что версия в теге совпадает с `app.json`,
собирает и подписывает только это приложение ключом из секрета `STORE_PRIVATE_KEY`, создаёт релиз
`weather-v1.2.0` с `weather.kapp` и коммитит `catalog/index.json` в `main`. Версия не совпала —
job падает, ничего не публикуется.
