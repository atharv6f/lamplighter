// The form that adds a repository, and changes one the owner already has:
// the folder picked in the Mac's own file panel, which the service reads,
// then the name, the remote, the push token's row, the test command and
// how long the tests may run. "Add repository" sends it with the mark of
// the list the page read.

import AppKit
import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The form that adds or changes a repository.
struct RepoFormScreen: View {
    let context: ScreenContext
    @State private var form: RepoForm

    init(editing: String?, context: ScreenContext) {
        self.context = context
        let form = RepoForm(editing: editing, loader: context.source.loader, acts: context.acts)
        // A picture of the form opens it on a folder the service has read.
        if case .string(let folder) = context.local["repos.folder"] {
            form.filled(from: folder)
        }
        _form = State(initialValue: form)
    }

    var body: some View {
        let loader = context.source.loader
        let list = loader.state(Calls.repoList, RepoListParams())
        PlacePage(form.editing == nil ? ConnectionsWords.addRepo : ConnectionsWords.changeRepo) {
            BackLink(ConnectionsWords.reposTitle) { context.navigation.back() }
        } content: {
            RepoFormFields(form: form, pushToken: pushTokenLine(pushTokenRead(context))) {
                chooseFolder { path in Task { await form.picked(path) } }
            }
            RepoFormFoot(form: form, list: list, context: context)
        }
        .holdingRead(Calls.repoList, RepoListParams(), in: loader)
        .modifier(PushTokenRead(context: context))
        .onChange(of: list, initial: true) { _, list in
            guard let name = form.editing, case .loaded(let answer) = list,
                let repo = answer.repos.first(where: { $0.name == name })
            else { return }
            form.start(from: repo)
        }
    }
}

/// The Mac's own file panel, for one folder. The app is not sandboxed, so
/// the path is all the service needs.
@MainActor private func chooseFolder(_ picked: @escaping @MainActor (String) -> Void) {
    let panel = NSOpenPanel()
    panel.canChooseDirectories = true
    panel.canChooseFiles = false
    panel.allowsMultipleSelection = false
    panel.begin { response in
        guard response == .OK, let url = panel.url else { return }
        picked(url.path(percentEncoded: false))
    }
}

/// The form's rows, in the canvas's order.
private struct RepoFormFields: View {
    @Bindable var form: RepoForm
    let pushToken: AppWords
    let choose: () -> Void

    var body: some View {
        SettingsGroup {
            SettingsRow {
                Phrase(ConnectionsWords.yourFolder, .itemTitle)
            } detail: {
                Phrase(ConnectionsWords.yourFolderLine, .itemDetail)
            } control: {
                Button(action: choose) {
                    if let folder = form.folder {
                        Text(verbatim: folder)
                    } else {
                        Text(verbatim: ConnectionsWords.chooseFolder.text)
                    }
                }
                .buttonStyle(.canvas(.line, height: .small))
            }
            if let problem = form.problem {
                MarkedTextView(problem, role: .note, outsideLabel: ConnectionsWords.serviceSays)
            } else if form.couldNotLook {
                Phrase(ConnectionsWords.folderNotRead, .note)
            }
            SettingsRow {
                Phrase(ConnectionsWords.nameLabel, .itemTitle)
            } detail: {
                Phrase(ConnectionsWords.nameLine, .itemDetail)
            } control: {
                // A repository the owner has keeps its name: the service
                // saves by name.
                if let editing = form.editing {
                    RecordTextView(RecordText(editing, look: .mono), role: .itemDetail)
                } else {
                    TextField(text: $form.name, prompt: Text(verbatim: "")) {
                        Text(verbatim: ConnectionsWords.nameLabel.text)
                    }
                    .monoFieldLook()
                    .emptyWords(ConnectionsWords.nameExample, isEmpty: form.name.isEmpty)
                    .frame(width: 320)
                }
            }
            if let branch = form.looked?.defaultBranch {
                SettingsRow {
                    Phrase(ConnectionsWords.defaultBranch, .itemTitle)
                } control: {
                    RecordTextView(RecordText(branch, look: .mono), role: .itemDetail)
                }
            }
        }
        SettingsGroup(ConnectionsWords.onGitHub) {
            SettingsRow {
                Phrase(ConnectionsWords.remoteLabel, .itemTitle)
            } detail: {
                Phrase(ConnectionsWords.remoteLine, .itemDetail)
            } control: {
                TextField(text: $form.remote, prompt: Text(verbatim: "")) {
                    Text(verbatim: ConnectionsWords.remoteLabel.text)
                }
                .monoFieldLook()
                .emptyWords(ConnectionsWords.remoteExample, isEmpty: form.remote.isEmpty)
                .frame(width: 320)
            }
            SettingsRow {
                Phrase(ConnectionsWords.pushTokenShort, .itemTitle)
            } detail: {
                Phrase(pushToken, .itemDetail)
            }
        }
        SettingsGroup(ConnectionsWords.tests, note: ConnectionsWords.commandSplitAtSpaces) {
            SettingsRow {
                Phrase(ConnectionsWords.commandLabel, .itemTitle)
            } detail: {
                Phrase(ConnectionsWords.commandLine, .itemDetail)
            } control: {
                TextField(text: $form.testCommand, prompt: Text(verbatim: "")) {
                    Text(verbatim: ConnectionsWords.commandLabel.text)
                }
                .monoFieldLook()
                .emptyWords(ConnectionsWords.commandExample, isEmpty: form.testCommand.isEmpty)
                .frame(width: 320)
            }
            SettingsRow {
                Phrase(ConnectionsWords.stopThemAfter, .itemTitle)
            } control: {
                MinutesChoice(minutes: $form.testMinutes)
            }
        }
    }
}

/// How long the tests may run: the form's choices, and the repository's
/// own time when it is none of them.
private struct MinutesChoice: View {
    @Binding var minutes: Int

    var body: some View {
        HStack(spacing: Space.related) {
            ForEach(Array(Set(RepoForm.minuteChoices + [minutes])).sorted(), id: \.self) { choice in
                Button {
                    minutes = choice
                } label: {
                    Text(verbatim: ConnectionsWords.minutes(choice).text)
                }
                .buttonStyle(.canvas(minutes == choice ? .ink : .line, height: .small))
                .accessibilityAddTraits(minutes == choice ? .isSelected : [])
            }
        }
    }
}

/// "Add repository" or "Save", "Cancel", and what the save did. Once the
/// save is done the page goes back to the list.
private struct RepoFormFoot: View {
    let form: RepoForm
    let list: ReadState<RepoListReturns>
    let context: ScreenContext

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            HStack(spacing: Space.blocks) {
                if case .failed = list {
                    MemoryReadFailed {
                        Task {
                            await context.source.loader.tryAgain(Calls.repoList, RepoListParams())
                        }
                    }
                } else if case .loaded(let answer) = list {
                    MemoryActButton(
                        form.editing == nil ? ConnectionsWords.addRepoShort : MemoryWords.save,
                        kind: .ink, maySend: context.memoryMaySend(Calls.repoSave),
                        state: form.save?.state
                    ) { Task { await form.saveIt(shown: answer.rev) } }
                    .disabled(form.repo == nil)
                }
                Button {
                    context.navigation.back()
                } label: {
                    Text(verbatim: MemoryWords.cancel.text)
                }
                .buttonStyle(.canvas(.line))
                if case .loaded = list, let why = form.notReadyBecause {
                    Phrase(why, .note)
                }
            }
            MemoryAfter(control: form.save, zone: context.zone)
        }
        .onChange(of: form.save?.state) { _, state in
            if state == .done { context.navigation.back() }
        }
    }
}
