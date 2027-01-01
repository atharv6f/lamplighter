"""The wire of every capability that has parts of its own, one line each.

A capability adds its line here, and its wire in its own
`wire_<capability>.py`. Only `app/main.py` reads this list, and hands it
to the service and the reader, which run every wire when they build the
link: a wire may then use the service's own types without a loop in the
imports.
"""

from lamplighter.app.link.own_parts import Wire
from lamplighter.app.link.wire_app_models import wire_app_models
from lamplighter.app.link.wire_artifact_files import wire_artifact_files
from lamplighter.app.link.wire_artifact_sends import (
    wire_artifact_sends,
    wire_came_back,
    wire_handed_calls,
)
from lamplighter.app.link.wire_artifacts import (
    wire_artifact_changes,
    wire_artifact_updates,
    wire_artifacts,
    wire_document_typing,
)
from lamplighter.app.link.wire_audit import wire_audit, wire_label_giving
from lamplighter.app.link.wire_bench import wire_bench
from lamplighter.app.link.wire_chat_links import wire_chat_links
from lamplighter.app.link.wire_checks import wire_check_trying, wire_checks
from lamplighter.app.link.wire_coding import wire_coding
from lamplighter.app.link.wire_comments import wire_comments
from lamplighter.app.link.wire_compare import wire_compare
from lamplighter.app.link.wire_connectors import wire_connectors
from lamplighter.app.link.wire_deleted import wire_deleted
from lamplighter.app.link.wire_developer import wire_developer
from lamplighter.app.link.wire_disk_folders import wire_disk_folders
from lamplighter.app.link.wire_files import wire_files
from lamplighter.app.link.wire_folders import wire_folders
from lamplighter.app.link.wire_images import wire_images
from lamplighter.app.link.wire_improvement import wire_improvement
from lamplighter.app.link.wire_job_drafting import wire_job_drafting
from lamplighter.app.link.wire_job_rehearsing import wire_job_rehearsing
from lamplighter.app.link.wire_jobs import wire_jobs
from lamplighter.app.link.wire_manage_sessions import wire_manage_sessions
from lamplighter.app.link.wire_memory import wire_memory
from lamplighter.app.link.wire_memory_test import wire_memory_test
from lamplighter.app.link.wire_model_hub import wire_model_hub
from lamplighter.app.link.wire_model_tests import wire_model_tests
from lamplighter.app.link.wire_models import wire_models
from lamplighter.app.link.wire_page_layouts import wire_page_layouts
from lamplighter.app.link.wire_pause_work import wire_pause_work
from lamplighter.app.link.wire_phone import wire_phone
from lamplighter.app.link.wire_privacy import wire_privacy
from lamplighter.app.link.wire_protections import wire_protections
from lamplighter.app.link.wire_put_off import wire_put_off
from lamplighter.app.link.wire_quiet_lanes import wire_quiet_lanes
from lamplighter.app.link.wire_reply_place import wire_reply_place
from lamplighter.app.link.wire_reruns import wire_reruns
from lamplighter.app.link.wire_run_record import (
    wire_attention_sessions,
    wire_run_record,
)
from lamplighter.app.link.wire_safe_mode_messages import wire_safe_mode_messages
from lamplighter.app.link.wire_search import wire_search
from lamplighter.app.link.wire_secrets import wire_secrets
from lamplighter.app.link.wire_self_tests import wire_self_tests
from lamplighter.app.link.wire_sessions import wire_session_shelf, wire_sessions
from lamplighter.app.link.wire_sheets import wire_sheets
from lamplighter.app.link.wire_signed_confirmation import wire_signed_confirmation
from lamplighter.app.link.wire_sites import wire_sites
from lamplighter.app.link.wire_skill_adding import wire_skill_adding
from lamplighter.app.link.wire_skills import wire_skill_uses
from lamplighter.app.link.wire_things import wire_things
from lamplighter.app.link.wire_undo import wire_undo
from lamplighter.app.link.wire_usage import wire_usage
from lamplighter.app.link.wire_version import wire_version

WIRES: tuple[Wire, ...] = (
    wire_sessions,
    wire_session_shelf,
    wire_folders,
    wire_disk_folders,
    wire_put_off,
    wire_images,
    wire_files,
    wire_run_record,
    wire_attention_sessions,
    wire_quiet_lanes,
    wire_undo,
    wire_coding,
    wire_jobs,
    wire_job_drafting,
    wire_job_rehearsing,
    wire_audit,
    wire_label_giving,
    wire_checks,
    wire_check_trying,
    wire_manage_sessions,
    wire_reply_place,
    wire_safe_mode_messages,
    wire_search,
    wire_version,
    wire_skill_uses,
    wire_skill_adding,
    wire_models,
    wire_app_models,
    wire_model_hub,
    wire_model_tests,
    wire_usage,
    wire_privacy,
    wire_pause_work,
    wire_bench,
    wire_compare,
    wire_memory,
    wire_memory_test,
    wire_secrets,
    wire_page_layouts,
    wire_phone,
    wire_connectors,
    wire_improvement,
    wire_sites,
    wire_signed_confirmation,
    wire_developer,
    wire_protections,
    wire_reruns,
    wire_self_tests,
    wire_deleted,
    wire_things,
    wire_artifacts,
    wire_artifact_changes,
    wire_artifact_updates,
    wire_document_typing,
    wire_sheets,
    wire_artifact_files,
    wire_artifact_sends,
    wire_came_back,
    wire_handed_calls,
    wire_chat_links,
    wire_comments,
)
