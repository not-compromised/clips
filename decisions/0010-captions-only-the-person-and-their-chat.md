# Captions carry only the person and their Discord or game chat

Date: 2026-11-28
Covers: clips/shorts.py, clips/gametext.py, the captions on shorts, drop-area and long-video shorts

The yellow captions show only what the person says and what others in their Discord or game chat say, never the game: "I only want the edited captions for each clip to only include what i say and others in my discord or game chat, not game commentary." A clip has one mixed sound track, so the program reads the game's own on-screen subtitles (Windows' text reader) and leaves out speech that matches them (`clips/gametext.py`). This works for games that print their characters' lines, such as GTA with subtitles on: keep them on. It does not catch game voices the game does not print: radio songs, announcers, games without subtitles.

Turned down for now: telling voices apart by how they sound. It would need the person to say which voices are friends; offer it if game voices still get through.
