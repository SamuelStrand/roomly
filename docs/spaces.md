# Spaces: catalog of rooms

The `spaces` app keeps buildings, room types, equipment and rooms. Names are
stored in three languages: `name` (English), `name_ru` and `name_kk`. The API
returns the name in the user's language and falls back to English when a
translation is empty.

## Tables

| Model | Fields | Rules |
|---|---|---|
| `Building` | `name`, `name_ru`, `name_kk` | `name` is unique |
| `SpaceType` | `name`, `name_ru`, `name_kk` | `name` is unique |
| `Equipment` | `name`, `name_ru`, `name_kk` | `name` is unique |
| `Space` | `building`, `space_type`, `name`, `name_ru`, `name_kk`, `number`, `floor`, `capacity`, `is_active` | `number` is unique inside a building, `capacity > 0` |
| `SpaceEquipment` | `space`, `equipment` | one link per pair |

A building, type or equipment item used by a room can't be deleted
(`409 protected`). Deleting a room deletes its equipment links.

## API

All endpoints are under `/api/v1/` and need a signed-in active account.

| Endpoint | Who | What |
|---|---|---|
| `buildings/`, `space-types/`, `equipment/` | read: everyone; write: staff with the model permission | CRUD, no `PUT` |
| `spaces/` | read: everyone (inactive rooms only for staff with `view_space`); write: staff with the model permission | CRUD, filters `?building=&space_type=&min_capacity=&equipment=&is_active=` |
| `space-equipment/` | same as `spaces/` | links between rooms and equipment |
| `spaces/catalog/` | everyone | active rooms with building, type and equipment, cached |
| `spaces/exports/` | staff with `view_space` | `POST` a CSV export, `GET {job_id}/`, `GET {job_id}/download/` |
| `spaces/usage-summary/` | staff with `view_space` | booking counts per room for the last 7 days |

Names are written as:

```json
{"name_translations": {"en": "Library", "ru": "Библиотека", "kk": "Кітапхана"}}
```

## Background work

| What | Where | When |
|---|---|---|
| Catalog cache | Redis, 10 minutes per language | refreshed by `refresh_catalog_cache` after any catalog change |
| CSV export | Redis, 15 minutes, owner only | built by `export_room_inventory`, 5 requests per minute per user |
| Usage summary | Redis, 48 hours | built by `build_room_usage_summary` every day at 07:00 (Beat) |

The summary counts approved and completed bookings by the local date they
start, from 7 days ago to yesterday. It has no personal data. If Redis is down
or there is no snapshot, the API counts from the database.

## Catalog recovery

After a change, Roomly tries to switch the catalog key up to three times.
If all attempts fail, the old data can stay in Redis for up to 10 minutes.
When Redis is back, run this in the same Roomly environment:

```bash
python manage.py shell -c "from apps.spaces.catalog import new_generation; new_generation()"
```

The next request for each language loads fresh data. Other Redis keys stay unchanged.

## Demo data

```bash
python manage.py seed_spaces
```

Creates 2 buildings, 3 room types, 4 equipment items and 4 rooms with real
names in English, Russian and Kazakh. Running it again doesn't create copies.