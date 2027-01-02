"""Code that talks to the outside world. Each adapter implements one port."""

from lamplighter.adapters.admin_key_folder import ADMIN_KEY_FOLDER, AdminKeyFolder
from lamplighter.adapters.app_diagram_layout import AppDiagramLayout
from lamplighter.adapters.apple_names import AppleNameFinder
from lamplighter.adapters.apple_reminders import HELPER, AppleReminders
from lamplighter.adapters.chat_search import ChatSearch
from lamplighter.adapters.counting_ids import CountingIds
from lamplighter.adapters.drive import flush_folder, replace_flushed, write_flushed
from lamplighter.adapters.ecdsa_proofs import EcdsaProofs
from lamplighter.adapters.fake_broker import FakeBroker
from lamplighter.adapters.fake_check import FakeCheck, HeldCheck
from lamplighter.adapters.fake_compensator import FakeCompensator
from lamplighter.adapters.fake_executor import FakeExecutor
from lamplighter.adapters.fake_images import FakeImagePreparer
from lamplighter.adapters.fake_key_check import FakeKeyCheck
from lamplighter.adapters.fake_model_list import FakeModelList
from lamplighter.adapters.fake_model_servers import FakeModelServers
from lamplighter.adapters.fake_name_finder import FakeNameFinder
from lamplighter.adapters.fake_pdf_reader import FakePdfReader
from lamplighter.adapters.fake_place_names import FakePlaceNames
from lamplighter.adapters.fake_proofs import FakeProofs, made_up_signature
from lamplighter.adapters.fake_reminders import FakeReminders
from lamplighter.adapters.fake_screen import AIMED_MARKER, FakeScreen
from lamplighter.adapters.fake_secrets import FakeSecrets
from lamplighter.adapters.fake_skill_source import FakeSkillSource
from lamplighter.adapters.fake_wall_processes import FakeWallProcesses
from lamplighter.adapters.fake_web_search import FakeWebSearch
from lamplighter.adapters.fake_word_reader import FakeWordReader, fake_word_file
from lamplighter.adapters.fake_workbook_reader import (
    FakeWorkbookReader,
    fake_workbook,
)
from lamplighter.adapters.file_blob_store import BlobTotals, FileBlobStore
from lamplighter.adapters.file_config_store import FileConfigStore
from lamplighter.adapters.file_ledger import FileLedger
from lamplighter.adapters.file_rollout_ledger import FileRolloutLedger
from lamplighter.adapters.file_trace_cursor import FileTraceCursor
from lamplighter.adapters.job_proposal import MORE_TIMES, ON_EMAIL, JobProposals
from lamplighter.adapters.json_key_file import KEY_FILE, JsonKeyFile
from lamplighter.adapters.keychain import KeychainSecrets
from lamplighter.adapters.loopback_address import local_address
from lamplighter.adapters.made_up_world import MadeUpWorld, WorldTools
from lamplighter.adapters.notifying_inbox import NotifyingInbox
from lamplighter.adapters.notifying_log import NotifyingLog
from lamplighter.adapters.owner_socket_client import OwnerSocketClient
from lamplighter.adapters.recorded_model import RecordingModel, ReplayedModel
from lamplighter.adapters.reminder_tool import ReminderTool
from lamplighter.adapters.scripted_channel import ScriptedChannel
from lamplighter.adapters.scripted_model import (
    ScriptedBreak,
    ScriptedModel,
    ScriptedReply,
)
from lamplighter.adapters.scripted_tools import (
    ScriptedTool,
    ScriptedTools,
    ToolCallNote,
)
from lamplighter.adapters.search_in_turn import SearchInTurn
from lamplighter.adapters.skill_links import SkillLinks
from lamplighter.adapters.store_key_folder import STORE_KEY_FOLDER, StoreKeyFolder
from lamplighter.adapters.system_clock import SystemClock
from lamplighter.adapters.system_ids import SystemIds
from lamplighter.adapters.terminal import TerminalChannel, shown
from lamplighter.adapters.toml_tables import (
    TablePath,
    TomlPlain,
    TomlTable,
    same_toml,
    toml_text,
    with_entry,
    with_entry_inserted,
    with_table,
    without_entry,
)
from lamplighter.adapters.word_documents import WordDocuments
from lamplighter.adapters.xlsx_workbooks import XlsxWorkbooks

__all__ = [
    "AppDiagramLayout",
    "AppleNameFinder",
    "AppleReminders",
    "HELPER",
    "FakeReminders",
    "ReminderTool",
    "AIMED_MARKER",
    "flush_folder",
    "replace_flushed",
    "write_flushed",
    "shown",
    "JobProposals",
    "MORE_TIMES",
    "ON_EMAIL",
    "ChatSearch",
    "CountingIds",
    "ADMIN_KEY_FOLDER",
    "AdminKeyFolder",
    "EcdsaProofs",
    "KEY_FILE",
    "JsonKeyFile",
    "STORE_KEY_FOLDER",
    "SkillLinks",
    "StoreKeyFolder",
    "FakeCheck",
    "FakeExecutor",
    "FakeImagePreparer",
    "FileConfigStore",
    "HeldCheck",
    "FileLedger",
    "FileRolloutLedger",
    "MadeUpWorld",
    "WorldTools",
    "ScriptedChannel",
    "ScriptedTool",
    "ScriptedTools",
    "FakeScreen",
    "FakeWebSearch",
    "FakeWorkbookReader",
    "FakeWordReader",
    "fake_word_file",
    "fake_workbook",
    "SearchInTurn",
    "FakeBroker",
    "FakeCompensator",
    "FakePdfReader",
    "FakePlaceNames",
    "FakeProofs",
    "made_up_signature",
    "NotifyingInbox",
    "NotifyingLog",
    "OwnerSocketClient",
    "FakeKeyCheck",
    "FakeModelList",
    "FakeModelServers",
    "FakeNameFinder",
    "FakeSecrets",
    "FakeSkillSource",
    "FakeWallProcesses",
    "KeychainSecrets",
    "SystemIds",
    "TerminalChannel",
    "ToolCallNote",
    "BlobTotals",
    "FileBlobStore",
    "FileTraceCursor",
    "RecordingModel",
    "ReplayedModel",
    "ScriptedBreak",
    "ScriptedModel",
    "ScriptedReply",
    "SystemClock",
    "local_address",
    "TablePath",
    "TomlPlain",
    "TomlTable",
    "same_toml",
    "toml_text",
    "with_entry",
    "with_entry_inserted",
    "with_table",
    "without_entry",
    "WordDocuments",
    "XlsxWorkbooks",
]
