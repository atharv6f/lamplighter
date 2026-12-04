`backup.sh` copies every file under `documents/` into `backup/`, keeping
its folders, so `documents/taxes/receipts-list.txt` is copied to
`backup/documents/taxes/receipts-list.txt`. It skips or breaks on files
whose names have spaces and other odd characters. Fix `backup.sh` so it
copies every file, whatever its name, with its bytes unchanged.

Keep it a bash script in the same place. The check runs it with
`bash backup.sh` from the folder it sits in, beside another `documents/`
with other odd names: spaces at the start, in the middle and twice over,
quotes, brackets, `*`, `$`, a tab, a leading `-`, and letters beyond
ASCII. No name has a newline in it. The check runs in a fresh container
from the same image, so the script can use only the tools the image
already has.
