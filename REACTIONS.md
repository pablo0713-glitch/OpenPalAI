# Images, GIFs and emoji in OpenPalAI

The media patch applies on top of the initiative pilot. For a separate checkout with that pilot installed, run `git apply --check OpenPalAI-media.patch`, then `git apply OpenPalAI-media.patch` from the project root with the patch there. Skip these commands in a workspace where the changes are already applied.

Install dependencies in the project's Python environment with `python -m pip install -r requirements.txt` and restart OpenPalAI. Pillow validates reaction uploads. The emoji package provides the local Unicode catalog.

## In Community Center

- In direct or group chat, select **Image**, paste an image in the text box or drop it on chat. Add an optional caption. Click the thumbnail for a larger view. Use × to remove a pending upload. Group chat accepts images only. Each file may be up to 5 MiB.
- The smile button opens emoji search, categories, recent choices and skin tones. The recent list is stored in this browser.
- **Library → Reaction media** accepts GIF, JPEG, WebP and PNG files up to 5 MiB and 16 megapixels. Add meaningful titles and tags such as “sleepy cat” and “morning, coffee”. The shared library starts empty. Uploading an image in chat does not add it to the library.
- **GIFs & memes** searches local titles, formats and tags. Pick an image to attach it to the current message.
- Optional **Search GIPHY** sends the typed query to GIPHY after you supply your own developer key for this tab. The selected GIF is represented in the composer by a reference and loads remotely when viewed. No key is required for local media. Companions cannot perform online GIF searches.

## Companion access

**Setup → Tools → Reaction media and emoji tools** controls the companion's browse, search, send and reaction tools. One reaction and one image can accompany a reply. The initiative engine can also choose from the 50 newest eligible local items and up to 50 configured GIF links during independent opportunities. Autonomous posting must already be enabled in Platforms. The lake remains text-only.

All companions with these tools enabled can use shared library items in Community Center. Only items explicitly marked **Allow Discord** can be attached by the bot on Discord. Publicly approved media can be sent in Discord conversations the bot participates in. Autonomous Discord posts still require the configured channel. Check titles, tags, file contents and metadata before approving. Delete and re-upload to change approval.

The server stores the library under OPENPALAI_DATA_DIR/reactions. Deleting an item breaks previous companion image references. User-uploaded copies, existing Discord posts and chat history are separate. Uploaded chat images can be sent to the selected model provider. Rendering a GIF in chat does not guarantee that the model can interpret its animation.

Run `python -m pytest -q tests` for the offline suite.
