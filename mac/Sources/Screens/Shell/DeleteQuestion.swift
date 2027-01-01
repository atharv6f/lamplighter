// The question before anything is deleted, drawn over the whole window: what
// is deleted, its name, whether it can come back, then "Cancel" and "Delete". Every "Delete" of a row or a page opens it, and one press of the
// button in it deletes. If the service says no, the question stays and says
// why.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

// Whether a "Delete" is drawn, and what it asks. None is on the reader, which
// takes no act, or when the service doesn't offer the act.
@MainActor extension ScreenContext {
    /// Whether what this act deletes can be deleted from here.
    func canDelete<Params, Returns>(by act: Call<Params, Returns>) -> Bool {
        acts != nil && source.store.facts?.offers(act.row.capability) == true
    }

    /// Asks whether to delete a chat.
    func askToDelete(chat: SessionId) {
        guard let acts, let shown = source.store.sessions[chat] else { return }
        ask(ChatDelete(of: shown, in: source.store, acts: acts), acts)
    }

    /// Asks once whether to delete these chats: those picked, every one, or
    /// those in `folder`.
    func askToDelete(
        chats: [SessionId], _ group: ChatGroup = .picked, folder: FolderId? = nil
    ) {
        let shown = chats.compactMap { source.store.sessions[$0] }
        guard let acts,
            let picked = PickedDelete(
                of: shown, group, folder: folder.flatMap { source.store.folders[$0] },
                in: source.store, acts: acts)
        else { return }
        ask(picked, acts)
    }

    /// Asks whether to delete a job.
    func askToDelete(job: JobId) {
        guard let acts else { return }
        ask(deletion(ofJob: job, acts: acts), acts)
    }

    /// Asks whether to delete a check.
    func askToDelete(check: JobId, named name: RecordText) {
        guard let acts else { return }
        ask(deletion(ofCheck: check, named: name, acts: acts), acts)
    }

    /// Asks whether to delete a job, or a change to one, that isn't saved.
    func askToDelete(draft: JobsDraftRow) {
        guard let acts else { return }
        ask(deletion(ofJobDraft: draft, acts: acts), acts)
    }

    /// Asks whether to delete a folder.
    func askToDelete(folder: FolderId) {
        guard let acts, let shown = source.store.folders[folder] else { return }
        ask(deletion(ofFolder: shown, acts: acts), acts)
    }

    /// Asks whether to delete a skill.
    func askToDelete(skill: SkillName) {
        guard let acts else { return }
        ask(deletion(ofSkill: skill, acts: acts), acts)
    }

    /// Asks whether to delete a fact.
    func askToDelete(fact: MemoryId, saying text: MarkedText) {
        guard let acts else { return }
        ask(deletion(ofFact: fact, saying: text, acts: acts), acts)
    }

    /// Asks whether to delete a comment on an artifact.
    func askToDelete(comment: CommentId, saying text: MarkedText) {
        guard let acts else { return }
        ask(deletion(ofComment: comment, saying: text, acts: acts), acts)
    }

    /// Asks whether to delete an artifact.
    func askToDelete(artifact: Artifact) {
        guard let acts else { return }
        ask(deletion(ofArtifact: artifact, acts: acts), acts)
    }

    /// Asks whether to empty the list of what was deleted.
    func askToEmpty(deleted: DeletedListReturns) {
        guard let acts else { return }
        let loader = source.loader
        let emptying = EmptyDeleted(deleted, acts: acts) {
            guard case .loaded(let now) = loader.state(Calls.deletedList, DeletedListParams())
            else { return nil }
            return now
        }
        ask(emptying, acts)
    }

    /// The deletion the window asks about now.
    var deletionAsked: (any Deletion)? {
        if let acts { deletions.askSeeded(acts: acts, in: source.store) }
        return deletions.shown(acts: acts, in: source.store)
    }

    /// The question for this deletion, whose own type its act's lines need.
    func question(_ deletion: some Deletion) -> AnyView {
        AnyView(DeleteQuestion(deletion: deletion, context: self))
    }

    /// Takes the question back.
    func cancelDelete() { deletions.cancel() }

    /// The act of the deletion asked about came to this state.
    func deleteCame(to state: ActState) {
        if state == .done, case .chats = deletionAsked?.thing { chatsInOrder.picking.end() }
        deletions.came(to: state, navigation: navigation)
    }

    private func ask(_ deletion: any Deletion, _ acts: ActRunner) {
        deletions.ask(deletion, acts: acts)
    }

    private var deletions: DeletionAsked { .of(navigation, local: local) }
}

extension View {
    /// Gives a row a menu with "Delete" in it, where the owner can delete
    /// what the row shows.
    @ViewBuilder func deletable(
        _ canDelete: Bool, at place: Alignment = .trailing, inset: CGFloat = 0,
        ask: @escaping () -> Void
    ) -> some View {
        if canDelete {
            rowMenu(DeletingWords.more, at: place, inset: inset) { DeleteEntry(ask: ask) }
        } else {
            self
        }
    }
}

/// "Delete" in a row's menu.
struct DeleteEntry: View {
    let ask: () -> Void

    var body: some View {
        Button(DeletingWords.delete.text, role: .destructive, action: ask)
    }
}

/// "Delete this job?"
private struct DeleteQuestion<Asked: Deletion>: View {
    let deletion: Asked
    let context: ScreenContext

    var body: some View {
        PageQuestion(close: context.cancelDelete) {
            Phrase(deletion.thing.question, .askTitle)
        } line: {
            VStack(alignment: .leading, spacing: Space.related) {
                if let name = deletion.name { DeletedName(name: name) }
                consequence
                PageActAfter(control: deletion.control, zone: context.zone, pressAgain: nil)
                if deletion.state == .ended(.notSent) {
                    Phrase(DeletingWords.notSent, .askWhy)
                }
            }
        } actions: {
            ActButton(
                DeletingWords.cancel, kind: .line, state: .ready, action: context.cancelDelete
            )
            // Escape reaches it wherever Tab took the keyboard. The question
            // itself hears the key only while it holds the keyboard.
            .keyboardShortcut(.cancelAction)
            // Sent, so there is nothing left to cancel.
            .disabled(isSending)
            ActButton(
                deletion.thing.yes, kind: .remove,
                state: isSending ? .sending : .ready, action: press
            )
            // Not at an end without being on its way: no answer came, and the
            // lines above offer to try again.
            .disabled(deletion.notYet != nil || !deletion.state.isAtAnEnd)
        }
        .ignoresSafeArea()
        // However it was done: at once, or after "Try again".
        .onChange(of: deletion.state) { _, state in context.deleteCame(to: state) }
    }

    /// What happens with it, or why it can't go yet. For a skill also the
    /// jobs that won't run without it, for chats the checks in them, for one the
    /// chats that used it too, and for a sheet the pages that won't work without it.
    @ViewBuilder private var consequence: some View {
        if let notYet = deletion.notYet {
            Phrase(notYet, .askWhy)
        } else {
            if deletion.chats.isEmpty {
                Phrase(deletion.thing.consequence, .askWhy)
            } else {
                ChatsGoLines(
                    consequence: deletion.thing.consequence, chats: deletion.chats,
                    context: context)
            }
            if case .skill(let skill) = deletion.thing {
                JobsStopWithoutLine(skill: skill, context: context)
            }
            if case .chat(let chat) = deletion.thing, context.takesLinks {
                ChatUsedInLine(session: chat, context: context)
            }
            if case .artifact(let sheet, .sheet) = deletion.thing, context.takesLinks {
                PagesStopWithoutLine(sheet: sheet, context: context)
            }
        }
    }

    private var isSending: Bool { deletion.state == .sending }

    private func press() {
        Task { await deletion.delete() }
    }
}

/// The name of what is deleted.
private struct DeletedName: View {
    let name: DeletableName

    var body: some View {
        switch name {
        case .chat(let name): ChatsInOrderChatName(name: name, role: .itemTitle)
        case .record(let name): RecordTextView(name, role: .itemTitle)
        case .marked(let text):
            MarkedTextView(inRow: text, role: .itemTitle, outsideLabel: ShellWords.fromOutside)
                .lineLimit(3)
        case .words(let words): Phrase(words, .itemTitle)
        }
    }
}
