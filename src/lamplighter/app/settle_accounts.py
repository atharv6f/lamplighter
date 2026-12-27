"""What the service puts right about your accounts as it starts."""

from lamplighter.app.account_rows import account_rows, rows_path, write_rows
from lamplighter.app.account_who import who_path
from lamplighter.app.connector_file import FileLimits, server_names, set_mapping_aside
from lamplighter.app.connector_save import drop_approval


def settle_accounts(own_dir: str, store_dir: str, limits: FileLimits) -> None:
    """Finish each disconnect a kill cut short, and give every account its row.

    With no row, a file you put in the folder and later delete by hand would
    leave no trace, and its id would be given to another account. Rows that do
    not read are left as they are, and hold every account back.
    """
    rows = account_rows(own_dir, store_dir, limits)
    if isinstance(rows, str):
        return
    for server in sorted(row.id for row in rows if row.removed):
        if server in server_names(own_dir):
            clear_account(own_dir, store_dir, server)
    if rows or rows_path(store_dir).exists():
        write_rows(store_dir, rows)


def clear_account(own_dir: str, store_dir: str, server: str) -> None:
    """Drop what is kept of an account whose row says it is removed, its file last."""
    drop_approval(store_dir, server)
    who_path(store_dir, server).unlink(missing_ok=True)
    set_mapping_aside(own_dir, server)
