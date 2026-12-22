// The sheet that adds an account: whose key it is, and the key. The key goes
// from the field's own box to the Keychain, and the app never shows it again.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// "Add an account".
struct AccountSheet: View {
    let presses: AccountAddPresses
    let context: ScreenContext
    /// The account is there.
    let added: (SettingsSecret) -> Void
    let close: () -> Void

    var body: some View {
        PageSheet(AccountAddWords.title, cancel: AccountAddWords.cancel, action: close) {
            AccountForm(presses: presses, context: context, added: added)
        }
    }
}

/// Whose key it is, and the key. The set-up draws it on a page of its own.
struct AccountForm: View {
    let presses: AccountAddPresses
    let context: ScreenContext
    /// The account is there.
    let added: (SettingsSecret) -> Void
    @State private var box = SecretBox()
    @State private var notOpened = false
    @Environment(\.webPageOpener) private var opener

    var body: some View {
        VStack(alignment: .leading, spacing: Space.inCard) {
            if presses.choices.count > 1 {
                Segments(
                    AccountAddWords.whose,
                    choices: presses.choices.map { ($0, $0.company ?? $0.words) },
                    picked: presses.picked, pick: { presses.pick($0) })
            }
            HStack(spacing: Space.related) {
                SecretField(presses.picked.words, box: box)
                    .emptyWords(presses.picked.words, isEmpty: box.isEmpty)
                    .onSubmit { connect() }
                Button(isChecking ? checking : AccountAddWords.connect.text) { connect() }
                    .buttonStyle(.canvas(.ink))
                    .disabled(isChecking || box.isEmpty)
            }
            HStack(alignment: .top, spacing: Space.inCard) {
                said.frame(maxWidth: .infinity, alignment: .leading)
                if let page = keyPage, let opener {
                    OutLink(AccountAddWords.getKey) {
                        Task { notOpened = await !opener.open(page) }
                    }
                }
            }
            if notOpened { Phrase(AccountAddWords.notOpened, .note) }
        }
        // Told when typing starts and when the start of a key is complete,
        // and not at every letter: the owner may pick another company between.
        .onChange(of: box.isEmpty) { tellTyped() }
        .onChange(of: SettingsSecret.modelKey(startingAs: { box.starts(with: $0) })) { tellTyped() }
    }

    private var isChecking: Bool { presses.stage == .checking }
    private var checking: String { AccountAddWords.checking.text }

    /// What became of the key, and where it is kept until then.
    @ViewBuilder private var said: some View {
        switch presses.stage {
        case .ready, .checking, .added: Phrase(AccountAddWords.kept, .itemDetail)
        case .rejected:
            Outcome(
                .fail, AccountAddWords.rejected(presses.picked.company ?? presses.picked.words))
        case .notSaved(let outcome):
            switch outcome.saying {
            case .words(let words)?: Outcome(.fail, words)
            case .message(let message)?: RecordTextView(message, role: .note)
            case nil: Outcome(.fail, AccountAddWords.notSaved)
            }
        case .notTold:
            VStack(alignment: .leading, spacing: Space.related) {
                Phrase(AccountAddWords.notTold, .note)
                TextLink(AccountAddWords.checkNow) {
                    Task {
                        await presses.tellNow()
                        closeOnceAdded()
                    }
                }
            }
        }
    }

    /// The page where the company makes a key, as the service names it.
    private var keyPage: String? {
        let read = context.source.loader.state(Calls.modelProviders, ModelProvidersParams())
        guard case .loaded(let answer) = read else { return nil }
        return answer.providers.first { $0.name == presses.picked.rawValue }?.keyPage
    }

    /// Emptying the field, as "Connect" does, is not typing.
    private func tellTyped() {
        guard !box.isEmpty else { return }
        presses.typed(startsWith: { box.starts(with: $0) })
    }

    private func connect() {
        guard !isChecking, !box.isEmpty else { return }
        let typed = box.take()
        Task {
            await presses.connect(typed)
            closeOnceAdded()
        }
    }

    private func closeOnceAdded() {
        if presses.stage == .added { added(presses.picked) }
    }
}
