# FIN-BKG-03: подтверждение

PostgreSQL 14.21 + Redis, 2026-12-16. «До» - dev `0472039`, «после» - `feat/fin-bkg-03` (`74baf88`).

## До / после, часы под контролем теста

Заявка владельца pending, 11:00-12:00. `django.utils.timezone.now` подменён; в строках с ожиданием
первое соединение держит `SELECT ... FOR UPDATE` на комнате, второе отправляет запрос в 10:59,
часы переводятся на 11:01, затем lock отпускается. Один и тот же скрипт на обоих коммитах.

| Запрос | До | После |
| --- | --- | --- |
| владелец, в 11:01, перенос на 15:00 | 200 | 403 `move_after_start` |
| менеджер, только комната, заявитель неактивен | 200 | 400 `inactive_user` |
| менеджер, в 11:01, только комната (начало остаётся в прошлом) | 200 | 400 `start_in_past` |
| владелец, PATCH в 10:59, ждал lock до 11:01 | 200 | 403 `move_after_start` |
| владелец, cancel в 10:59, ждал lock до 11:01 | 200 | 403 `cancel_after_start` |
| владелец, DELETE в 10:59, ждал lock до 11:01 | 204 | 403 `cancel_after_start` |

Коды ошибок закреплены тестами в `apps/bookings/test_moves.py`.

## Два соединения, PostgreSQL

- `WaitingAcrossStartTest`: move, cancel, DELETE через ожидание lock. После отказа строка брони
  та же по всем полям, уведомлений и задач 0.
- `ConcurrentMoveTest.test_two_moves_into_one_slot`: две брони из комнат 101 и 102 одновременно
  переносятся в 15:00 комнаты 103. Второй запрос ждёт lock целевой комнаты; итог 200 и
  400 `overlap`, вторая бронь осталась в 102.

## Исходный слот после отклонённого переноса

`MoveRecheckTest.test_original_slot_is_still_held_after_a_refused_move`: перенос 11:00 → 15:00,
на 15:00 стоит блокировка комнаты.

```text
GET availability 11:00-12:00  -> {"available": false, "reasons": ["overlap"]}
PATCH start=15:00 end=16:00   -> 400 blocked
GET availability 11:00-12:00  -> {"available": false, "reasons": ["overlap"]}
GET availability 16:00-17:00  -> {"available": true, "reasons": []}
```

## Как повторить

```sh
ROOMLY_USE_POSTGRES=True python manage.py test apps.bookings.test_moves
```

Нужны `ROOMLY_POSTGRES_*` и Redis; без PostgreSQL тесты с двумя соединениями пропускаются.
Новая строка перевода требует `compilemessages`. Полный набор: 190 тестов, OK, без пропусков
(на dev было 165).
