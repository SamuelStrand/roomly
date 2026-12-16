# FIN-BKG-03: правила переноса на момент записи

## Зачем

Воспроизведено на dev 0472039, PostgreSQL 14, заявка на 11:00:

| Запрос | Сейчас | Должно быть |
| --- | --- | --- |
| владелец в 11:01 переносит на 15:00 | 200 | 403 `move_after_start` |
| менеджер меняет только комнату, заявитель неактивен | 200 | 400 `inactive_user` |
| менеджер меняет только комнату начавшейся заявки | 200 | 400 `start_in_past` |
| владелец: PATCH отправлен в 10:59, ждёт lock, lock отпущен в 11:01 | 200 | 403 `move_after_start` |
| владелец: cancel, то же ожидание | 200 | 403 `cancel_after_start` |
| владелец: DELETE, то же ожидание | 204 | 403 `cancel_after_start` |

Причины: `start_in_past` и `inactive_user` в `Booking.clean` не смотрят на смену комнаты;
исходное начало ни с чем не сравнивается; `check_can_cancel` вызывается до lock.

## Подходы

1. **Callback в `save_with_locks`** (выбран): после lock и `refresh_from_db`, до `full_clean`.
   Все проверки прав и присваивания полей уходят в него. Один общий путь, одна транзакция.
2. Правило с актором внутрь `Booking.clean`: модель не знает пользователя, пришлось бы
   вешать его атрибутом на instance. Отмену/архив до lock это всё равно не чинит.
3. `atomic` + `lock_for_write` вручную в каждой из трёх service-функций: та же логика, три копии.

## Дизайн

- `apps/spaces/locking.py`: `save_with_locks(instance, change=None, new_space_id=None)`.
  Если `change` задан: `lock_for_write` → `instance.refresh_from_db()` → `change()` →
  `full_clean` → `save`. Без `change` поведение прежнее (spaces, schedules, create).
- `services.check_can_move(booking, space_id, start, end, user)`: `booking` - строка,
  прочитанная после lock. Перенос = изменилась комната, start или end. Запрещён, если
  заявка pending, исходный `start_time <= now`, и актор не «менеджер чужой заявки».
  Менеджер со своей заявкой - владелец (то же решение, что в FIN-BKG-02 для cancel).
  Не pending - прежний `details_locked` из `clean`.
- `update_booking(booking, data, user)`, `change_status`, `archive_booking`: проверка
  перехода, `check_can_cancel`, `check_can_move`, `cancels` и присваивания - внутри `change`.
  `queue_notice` остаётся после сохранения в той же транзакции.
- Новая комната присваивается уже после lock, поэтому `update_booking` передаёт
  `new_space_id`: иначе целевая комната не блокируется.
- В `check_can_move` отсутствующее или `None` поле (read-only, ошибка валидации) считается
  неизменённым.
- `Booking.clean`: `moved = rescheduled or room_changed` управляет `start_in_past` и
  `inactive_user`. Отмена и отклонение не являются переносом.
- Admin: `BookingAdminForm.clean` после `super().clean()` (lock уже взят) читает строку
  заново и вызывает тот же `check_can_move`; `PermissionDenied` → ошибка формы.
- Overlap, часы работы, блокировки уже проверяются в `full_clean` внутри этой транзакции;
  добавляются только тесты на перенос.
- Новая строка переводится на ru/kk, код описан в `docs/api-contract.md`.

## Не делаем

- Admin-отмена своей начавшейся брони менеджером: это FIN-BKG-02.
- Перечитывание прав актора из БД после lock: в карточке речь о времени и исходной брони.
- Миграций нет.
