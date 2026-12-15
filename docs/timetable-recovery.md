# Fix an old timetable after a Redis error

1. Find each room ID in the log message `Manual timetable recovery needed room=...`.
   If a block moved, check both rooms.
2. When Redis works again, run `python manage.py shell` in the app.
   Replace 42 with the room ID. Run this for each room. Do not clear all of Redis.

   ```python
   from django.core.cache import cache
   from apps.schedules.timetable import generation_key

   cache.delete(generation_key(42))
   ```

3. Open `GET /api/v1/schedules/rooms/42/timetable/` with the same room ID.
   Use `start` for the date you need. Check the first result in English, Russian
   and Kazakh. The hours and blocks must match the database.
