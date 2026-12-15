# Развёртывание стенда

Стек из пяти сервисов: `postgres`, `api` (миграции, загрузка банка вопросов, uvicorn), `worker` (очередь запусков кода), `docker-socket-proxy` (единственный сервис с доступом к сокету Docker) и `web` (nginx: статический клиент Flutter и прокси `/api`). Снаружи опубликован только `web`.

## Локальный запуск

Команды из корня репозитория, нужен Docker.

```bash
cp deploy/.env.example deploy/.env        # заполнить пароли и LLM_*; для проверки без модели LLM_PROVIDER=fake
docker build -f sandbox/Dockerfile.runner -t interview-sandbox:latest sandbox
(cd client && flutter build web --release --dart-define=API_BASE_URL=/api)
docker compose -f deploy/docker-compose.yml --env-file deploy/.env up -d --build
```

Клиент открывается на `http://localhost:8080`. До обновления клиента проверяйте API через `/docs` на локальном порту uvicorn. Старые демо-аккаунты действуют только в автономном клиенте. Порядок входа описан в [плане выпуска](../docs/release.md).

Образ песочницы собирается отдельно: через docker-socket-proxy образы собирать и скачивать нельзя (`IMAGES=0`). Логи обработчика: `docker compose -f deploy/docker-compose.yml logs -f worker`.

Проверка: создать интервью `POST /api/interviews`, дойти до задачи, отправить код `POST /api/interviews/{id}/runs` и опрашивать `GET /api/runs/{id}`: статус доходит до `done`, а `docker ps -a` после запуска не содержит контейнеров песочницы.

Остановка `docker compose ... stop` отправляет обработчику SIGTERM: он перестаёт брать новые запуски и за 30 с доводит начатые.

## Выкладка по тегу

Тег `vX.Y.Z` запускает `.github/workflows/deploy.yml`: собираются и публикуются в GHCR образы `sandbox`, `server` и `web`, затем по SSH выполняется выкладка: образы скачиваются, `docker compose up -d --no-build`, проверяется `/api/openapi.json`. Если проверка не прошла, возвращается предыдущий тег из файла `.release`. Откат вручную: запустить workflow с нужным тегом.

На сервере один раз: Docker и Docker Compose, каталог `DEPLOY_PATH` с копией каталога `deploy/` и файлом `deploy/.env`. В секретах репозитория: `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_SSH_KEY`, `DEPLOY_PATH`.

## Ежедневные резервные копии

Укажите BACKUP_PATH в deploy/.env с абсолютным путём к закрытому хранилищу вне диска приложения. Настройте на хранилище срок хранения, контроль места и оповещение, если свежая копия отсутствует более 25 часов. Из deploy запустите `docker compose --profile backups up -d backup`. Копия создаётся при запуске и затем через сутки после завершения предыдущей. Сервис не удаляет архивы.

Для пробного восстановления используйте `docker compose exec backup sh /opt/restore-check.sh /backups/имя.dump`. Проверка создаёт отдельную БД, выводит версию схемы и число записей, удаляет только созданную БД. Для аварийного восстановления остановите запись, восстановите выбранный архив через pg_restore в новую пустую БД, проверьте версию и данные, переключите DATABASE_URL и параметры резервирования. Сохраните прежнюю БД до проверки приложения.
