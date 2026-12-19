# NOTES — freehand_adv (рабочий форк FreeHand)
Создан 2026-12-18. Путь: ~/projects/freehand_adv/

## Что это
Полный клон microsoft/FreeHand (MIT, github.com/microsoft/FreeHand).
Не заменяет установленный в системе freehand.

## Версии (важно)
- HEAD репо: 3a712af, пакет 0.1.5
- Установленный (uv tool): 0.1.3 — отдельная копия
- Решение: работаем на HEAD; при строгом совпадении — ветка от тега v0.1.3

## Окружение (готово)
- uv sync --extra dev -> .venv (pytest, pyflakes)
- импорт ок: freehand.__version__==0.1.5 (src/freehand/)
- pyflakes чистый; git identity Wireless/wirelessm8@mail.ru
- origin=Wirelessm8/FreeHand (наш форк, пушим сюда); upstream=microsoft/FreeHand

## Команды (из каталога форка)
- Линт:  uv run pyflakes src tests .github/scripts
- Тест:  uv run pytest -q tests/<файл>
- CLI:   uv run freehand ...   (dev-копия)
- runtime/ должен stay stdlib-only py3.9

## Архитектура (разобрано)
- server.py `Hub`: один процесс, один токен, controllers dict, lock,
  busy()=any(c.busy). HTTP ThreadingHTTPServer; POST не блокируется;
  ответ через SSE /api/sessions/<id>/events
- control.py `Controller` (на чат): lock RLock, busy, queued, waiting, worker Thread
- submit(): busy -> в queued (FIFO внутри чата); иначе новый worker, busy=True
- work(): цикл ходов; finally busy=False
- Итог: FIFO есть на уровне ОДНОГО чата; между чатами — параллельно

## Безопасность web
loopback + токен на старте (token_urlsafe(24), кука freehand_token_{порт}
HttpOnly+SameSite=Strict) + пиннинг Host/Origin + CSP frame-ancestors none.
Нет понятия «пользователь»; агент = shell от OS-юзера (wireless).

## Узкое место (таймауты параллельных чатов)
llama-server -np 1 -> один слот инференса; модельные запросы всех чатов
сериализуются на нём. Это источник зависаний, а не очереди freehand.

## Цели
1. Глобальный FIFO по чатам (текущая тема): один чат до конца, остальные ждут.
   - Hub: глобальная queue.Queue + диспетчер; правка Controller.submit
   - Альтернатива: глобальный Semaphore(1)
   - Нужен interrupt, чтобы зависший чат не держал очередь вечно (есть stopping)
2. Мультипользовательность (позже): сложно не UI, а изоляция привилегий (shell)
3. Отдельно: self-hosted TOTP-шлюз перед харнессом

## Следующие шаги
- [ ] Ветка от HEAD (0.1.5) или от v0.1.3?
- [x] GitHub-форк Wirelessm8/FreeHand создан; origin указывает на него
- [ ] feature-branch под FIFO (напр. fifo-queue)
- [ ] Прототип глобальной очереди в Hub + гейт в submit

## Авторизационное окно вместо токена (исследование 2026-12-18)
Задача: заменить «токен в адресе, печатаемый в консоль» на окно авторизации.
Вывод: РЕАЛЬНО минимальными правками. Токен остаётся внутренним секретом;
меняется только «дверь» — вместо ?token=URL показываем логин-форму.

### Как сейчас (0.1.5)
- Hub.__init__ (server.py:240): token = secrets.token_urlsafe(24)
- server.address() (server.py:1306): строка http://127.0.0.1:PORT/?token=TOKEN
- cli.cmd_web (cli.py:937): печатает «Freehand is at URL» + webbrowser.open(URL)
- do_GET (server.py:863): по ?token= сверяет, ставит куку freehand_token_{порт}, 303 на /
- allowed(): Host-пиннинг + Origin + токен (кука или Bearer)
- auth.json = creds провайдеров (ChatGPT), НЕ web-вход

### Дизайн (Подход A — минимальный)
Сохранить hub.token и куку как есть; заменить фронт:
1. GET / без авторизации -> отдавать страницу входа (вместо 403)
2. POST /login -> сверить учётные данные -> при успехе поставить ту же куку
   (freehand_token_{порт}=hub.token) и 303 на /
3. печатать/открывать просто http://127.0.0.1:PORT/ (без токена)
Плюсы: переиспользуем проверенный токен/куку/Host/Origin; минимум кода.
Минус: нужно своё хранилище учётных данных (password hash / TOTP secret).

### Что решить (дизайн-ответвления)
- Способ входа: пароль? TOTP? оба?
- Где хранить: новый файл FREEHAND_HOME/web_auth.json (0600, атомарно,
  как auth.json) — НЕ мешать auth.json провайдеров
- Первый запуск: нет creds -> задать пароль через CLI / показать одноразовый
- Rate-limit попыток входа (от брутфорса)
- Host/Origin-проверка сохраняется и для login-страницы

### PoC (experiments/auth_window_poc.py, порт 8124, НЕ 8123)
Проверено end-to-end:
- GET / без куки -> 303 на /login
- POST /login неверный -> 401
- POST /login верный -> 303 + Set-Cookie (HttpOnly;SameSite=Strict) с токеном
- GET / с кукой -> «приложение»
Токен наружу не отдаётся — пользователь видит только окно входа.

### Грабли, найденные
- parse_qs(bytes) возвращает bytes-ключи -> декодировать тело в str перед парсингом
  (в freehand тело JSON, но для form-эндпоинтов важно)
- bytes-литералы в Python не содержат кириллицу -> HTML через str.encode("utf-8")
- pkill -f <имя> зацепляет собственный шелл, если имя есть в команде -> убивать по PID

## Глобальная FIFO — реализация (ветка fifo-queue)
- src/freehand/fifo.py: GlobalFIFO (enabled/capacity; request/complete/state) + GLOBAL_FIFO singleton.
- control.py: send() — гейт через GLOBAL_FIFO.request (иначе событие globally_queued);
  work() finally — GLOBAL_FIFO.complete() -> begin_queued_turn следующего;
  begin_queued_turn — старт отложенного хода (зеркало первой половины send()).
- cli.py: --global_queue (вкл/выкл, default off), --parallel-chats N (ёмкость, default 1);
  --parallel-chats добавлен в VALUE_OPTIONS (иначе first_message резал значение как задачу).
- Тест: experiments/fifo_state_test.sh (порт 5647) — опрос state.busy: A работает ~4с, B ждёт,
  по завершении A B стартует, затем сам завершается. FIFO подтверждён.
- Лимит параллельных ходов = --parallel-chats (сейчас 1, соответствует llama -np 1).
