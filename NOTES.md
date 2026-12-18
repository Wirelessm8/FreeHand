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
