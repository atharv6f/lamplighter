"""The connection points: each port with contract tests, and the part filling it."""

import ast
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from lamplighter.ports import (
    ActStore,
    Anchor,
    ArtifactComments,
    ArtifactForm,
    ArtifactLibrary,
    ArtifactSends,
    ArtifactStore,
    BenchJobs,
    BlobStore,
    ChangesMade,
    ChangeStore,
    Channel,
    Check,
    ChildTools,
    Clock,
    Compensator,
    ConfigStore,
    Conversations,
    CredentialBroker,
    DeletedStore,
    DiagramLayout,
    DiskFolderStore,
    DocumentWriter,
    EffectLedger,
    EventLog,
    Executor,
    ExperimentLedger,
    FilesKeptHere,
    FindingStore,
    FolderStore,
    IdSource,
    ImagePreparer,
    Inbox,
    JobLedger,
    JobStore,
    KeyCheck,
    KeyFile,
    LinkStore,
    Mailbox,
    MemoryStore,
    ModelClient,
    ModelList,
    ModelServers,
    NameFinder,
    OperationStore,
    Outbox,
    PdfReader,
    PlaceNames,
    ProofCheck,
    PutOffStore,
    Reminders,
    RepoHost,
    RepoRemote,
    RolloutLedger,
    Screen,
    SecretStore,
    SentDocuments,
    SessionSearch,
    SheetCalculator,
    SkillSource,
    SlidesFile,
    SlidesLayout,
    TestRunner,
    ToolProvider,
    TraceCursor,
    TraceSink,
    TraceViewer,
    Undoer,
    WallProcesses,
    WebSearch,
    WordReader,
    WorkbookReader,
    WorkbookWriter,
    Workspace,
)


@dataclass(frozen=True)
class Point:
    """One port, the parts the service builds for it, and its contract test files.

    `parts` names the adapter that does the work: `app/main.py` wraps some
    in others, such as a store that redacts, and those are left out.
    `contract` names the files in `tests/contract/` that check the port.
    """

    port: type
    parts: tuple[str, ...]
    contract: tuple[str, ...]

    @property
    def name(self) -> str:
        """Give the point's name: its port's class."""
        return self.port.__name__

    @property
    def line(self) -> str:
        """Give what the port's callers can rely on: its docstring's first line."""
        return (self.port.__doc__ or "").strip().splitlines()[0]


POINTS: tuple[Point, ...] = (
    # Your service's anchor. The trial copy takes `StoreKeyFolder` instead.
    Point(Anchor, ("AdminKeyFolder",), ("test_key_anchor.py",)),
    Point(ActStore, ("SqliteActStore",), ("test_act_store.py",)),
    Point(
        ArtifactComments, ("SqliteArtifactComments",), ("test_artifact_comments.py",)
    ),
    Point(
        ArtifactForm,
        ("MarkdownDocuments", "SheetForm", "SlidesForm", "WhiteboardForm"),
        ("test_artifact_form.py",),
    ),
    Point(ArtifactLibrary, ("SqliteArtifactLibrary",), ("test_artifact_library.py",)),
    Point(ArtifactSends, ("SqliteArtifactSends",), ("test_artifact_sends.py",)),
    Point(
        ArtifactStore,
        ("SqliteArtifactStore",),
        (
            "test_artifact_store.py",
            "test_artifact_going_back.py",
            "test_artifact_look_ups.py",
        ),
    ),
    Point(BenchJobs, ("HarborJobs",), ("test_bench_jobs.py",)),
    Point(BlobStore, ("FileBlobStore",), ("test_blob_store.py",)),
    Point(Channel, ("TelegramChannel",), ("test_channel.py",)),
    Point(Check, ("ScriptCheck",), ("test_check.py",)),
    Point(ChangeStore, ("SqliteChangeStore",), ("test_change_store.py",)),
    Point(ChildTools, ("ChildToolsMap",), ("test_child_tools.py",)),
    Point(Clock, ("SystemClock",), ("test_clock.py",)),
    Point(Compensator, ("McpCompensator",), ("test_compensator.py",)),
    Point(ConfigStore, ("FileConfigStore",), ("test_config_store.py",)),
    Point(Conversations, ("SqliteConversations",), ("test_conversations.py",)),
    Point(CredentialBroker, ("OAuthBroker",), ("test_credential_broker.py",)),
    Point(DeletedStore, ("SqliteDeletedStore",), ("test_deleted_store.py",)),
    Point(EffectLedger, ("SqliteEffectLedger",), ("test_effect_ledger.py",)),
    Point(EventLog, ("SqliteEventLog",), ("test_event_log.py",)),
    Point(Executor, ("SeatbeltExecutor",), ("test_executor.py",)),
    Point(ExperimentLedger, ("FileLedger",), ("test_experiment_ledger.py",)),
    Point(DiskFolderStore, ("SqliteDiskFolderStore",), ("test_disk_folder_store.py",)),
    Point(FilesKeptHere, ("SqliteFilesKeptHere",), ("test_files_kept_here.py",)),
    Point(FindingStore, ("SqliteFindingStore",), ("test_finding_store.py",)),
    Point(FolderStore, ("SqliteFolderStore",), ("test_folder_store.py",)),
    Point(IdSource, ("SystemIds",), ("test_id_source.py",)),
    Point(ImagePreparer, ("PillowImagePreparer",), ("test_image_preparer.py",)),
    Point(Inbox, ("SqliteInbox",), ("test_inbox.py",)),
    Point(JobLedger, ("SqliteJobLedger",), ("test_job_ledger.py",)),
    Point(JobStore, ("SqliteJobStore",), ("test_job_store.py",)),
    Point(
        KeyCheck,
        ("AnthropicKeyCheck", "ChatAccount", "ResponsesKeyCheck"),
        ("test_key_check.py",),
    ),
    Point(KeyFile, ("JsonKeyFile",), ("test_key_file.py",)),
    Point(LinkStore, ("SqliteLinkStore",), ("test_link_store.py",)),
    Point(SentDocuments, ("GoogleDrive",), ("test_sent_documents.py",)),
    Point(Mailbox, ("GmailMailbox",), ("test_mailbox.py",)),
    Point(MemoryStore, ("FileMemoryStore",), ("test_memory_store.py",)),
    Point(ChangesMade, ("SqliteChangesMade",), ("test_changes_made.py",)),
    Point(
        ModelClient,
        (
            "AnthropicModel",
            "HostedChatModel",
            "LmStudioModel",
            "OllamaModel",
            "OpenAIChatModel",
            "ResponsesModel",
        ),
        ("test_model_client.py",),
    ),
    Point(ModelList, ("ChatAccount",), ("test_model_list.py",)),
    Point(ModelServers, ("LocalServers",), ("test_model_servers.py",)),
    Point(NameFinder, ("AppleNameFinder",), ("test_name_finder.py",)),
    Point(OperationStore, ("SqliteOperationStore",), ("test_operation_store.py",)),
    Point(Outbox, ("SqliteOutbox",), ("test_outbox.py", "test_outbox_lookups.py")),
    Point(PdfReader, ("PdfiumReader",), ("test_pdf_reader.py",)),
    Point(PlaceNames, ("McpPlaceNames",), ("test_place_names.py",)),
    Point(ProofCheck, ("EcdsaProofs",), ("test_proof_check.py",)),
    Point(PutOffStore, ("SqlitePutOffStore",), ("test_put_off_store.py",)),
    Point(Reminders, ("AppleReminders",), ("test_reminders.py",)),
    Point(RepoHost, ("GitHubRepos",), ("test_repo_host.py",)),
    Point(RepoRemote, ("GitRemote",), ("test_repo_remote.py", "test_several_repos.py")),
    Point(RolloutLedger, ("FileRolloutLedger",), ("test_rollout_ledger.py",)),
    Point(Screen, ("MlxScreen",), ("test_screen.py",)),
    Point(SecretStore, ("KeychainSecrets",), ("test_secret_store.py",)),
    Point(SessionSearch, ("SqliteSessionSearch",), ("test_session_search.py",)),
    Point(SheetCalculator, ("IronCalcCalculator",), ("test_sheet_calculator.py",)),
    Point(SkillSource, ("SkillLinks",), ("test_skill_source.py",)),
    Point(SlidesFile, ("PowerPointFile",), ("test_slides_file.py",)),
    Point(SlidesLayout, ("AppSlidesLayout",), ("test_slides_layout.py",)),
    Point(TestRunner, ("WallTestRunner",), ("test_test_runner.py",)),
    Point(
        ToolProvider,
        ("BuiltinTools", "BrowserTools", "CodingTools", "McpToolProvider"),
        ("test_tool_provider.py",),
    ),
    Point(TraceCursor, ("FileTraceCursor",), ("test_trace_cursor.py",)),
    Point(TraceSink, ("PhoenixSink",), ("test_trace_sink.py",)),
    Point(TraceViewer, ("PhoenixViewer",), ("test_trace_viewer.py",)),
    Point(Undoer, ("BuiltinUndoer",), ("test_undoer.py",)),
    Point(WallProcesses, ("SeatbeltWallProcesses",), ("test_wall_processes.py",)),
    Point(WebSearch, ("ParallelSearch", "KeenableSearch"), ("test_web_search.py",)),
    Point(DiagramLayout, ("AppDiagramLayout",), ("test_diagram_layout.py",)),
    Point(DocumentWriter, ("WordDocuments",), ("test_document_writer.py",)),
    Point(WordReader, ("DocxReader",), ("test_word_reader.py",)),
    Point(WorkbookReader, ("OpenpyxlReader",), ("test_workbook_reader.py",)),
    Point(WorkbookWriter, ("XlsxWorkbooks",), ("test_workbook_writer.py",)),
    Point(Workspace, ("GitWorkspace",), ("test_workspace.py",)),
)


def point_named(name: str) -> Point | None:
    """Give the point of that name, or None when there is none."""
    return next((point for point in POINTS if point.name == name), None)


def count_tests(point: Point, folder: Path) -> int:
    """Give how many test functions the point's contract files in `folder` hold.

    A file that is not there, as in a clone with no tests, counts none.
    A file that does not parse counts none too: it would not run.
    """
    return sum(_tests_in(folder / name) for name in point.contract)


def _tests_in(path: Path) -> int:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, UnicodeDecodeError):
        return 0
    return len(_test_functions(tree.body))


def _test_functions(body: Sequence[ast.stmt]) -> list[str]:
    # Only functions at the top of the file: pytest collects no other.
    kinds = (ast.FunctionDef, ast.AsyncFunctionDef)
    return [s.name for s in body if isinstance(s, kinds) and s.name.startswith("test_")]
