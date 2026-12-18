// The signed confirmation page, in the settings' frame: before a key and
// during a set-up, the three steps with their marks and what changes; with
// a key in use, every enrolled key, the notice of the last one set up, and
// the ways to replace and remove it. A picture draws the set-up its
// fixture gives in place of a live one.

import AppKit
import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The signed confirmation page.
struct SignedConfirmationPage: View {
    let context: ScreenContext
    /// The set-up, on a source with an act runner.
    @State private var setUp: KeySetUp?

    /// The route's view line.
    static let line = ViewLine(route: .settingsSignedConfirmation) { _, _, context in
        AnyView(SignedConfirmationPage(context: context).id(ObjectIdentifier(context.source)))
    }

    init(context: ScreenContext) {
        self.context = context
        // The main source's set-up is the app's, so a key being set up
        // outlives the page; another source's is made here. SwiftUI keeps
        // the first.
        _setUp = State(
            initialValue: context.keySetUp
                ?? context.acts.map { KeySetUp(acts: $0, loader: context.source.loader) })
    }

    var body: some View {
        // Only a picture's fixture holds facts of a set-up; in the apps what
        // only the views hold is empty, and the live set-up is drawn.
        let pictured = KeySetUpFacts(pictured: context.local)
        let facts = pictured == KeySetUpFacts() ? setUp?.facts ?? pictured : pictured
        let state = keyPageState(
            role: context.source.role, store: context.source.store, setUp: facts,
            zone: context.zone, now: context.now())
        PlacePage(
            SignedConfirmationWords.title,
            back: { SettingsBack(page: .signedConfirmation, navigation: context.navigation) },
            lead: { Phrase(lead(of: state), .lead) }
        ) {
            switch state {
            case .steps(let steps):
                KeyStepsView(steps: steps, setUp: setUp)
            case .done(let keys):
                KeysInUseView(keys: keys, setUp: setUp, context: context)
            case .reading:
                KeysNotRead(source: context.source)
            case .notHere:
                EmptyView()
            }
        }
        .task {
            guard let setUp else { return }
            await setUp.pageOpened()
            // The reads are held while the page is on screen: SwiftUI
            // cancels the task when it goes, and a sleep ends at once then.
            while !Task.isCancelled {
                try? await Task.sleep(for: .seconds(3600))
            }
            setUp.pageClosed()
        }
    }

    private func lead(of state: KeyPageState) -> AppWords {
        switch state {
        case .steps, .reading: SignedConfirmationWords.leadBefore
        case .done: SignedConfirmationWords.leadOn
        case .notHere: SignedConfirmationWords.notHere
        }
    }
}

/// The three steps, what stopped the set-up, what changes, and "Set up".
private struct KeyStepsView: View {
    let steps: KeySteps
    let setUp: KeySetUp?

    var body: some View {
        RowGroup(SignedConfirmationWords.stepsLabel) {
            ListRow(
                title: { Phrase(SignedConfirmationWords.makeTitle, .itemTitle) },
                detail: {
                    VStack(alignment: .leading, spacing: Space.inControl) {
                        Phrase(SignedConfirmationWords.makeDetail, .itemDetail)
                        if let newKey = steps.newKey {
                            KeyName(name: newKey, role: .itemDetail)
                        }
                    }
                },
                trailing: { StepMark(mark: steps.made, setUp: setUp) })
            ListRow(
                title: { Phrase(SignedConfirmationWords.registerTitle, .itemTitle) },
                detail: {
                    VStack(alignment: .leading, spacing: Space.blocks) {
                        Phrase(SignedConfirmationWords.registerDetail, .itemDetail)
                        if let command = steps.addCommand {
                            Phrase(SignedConfirmationWords.addHow, .itemDetail)
                            AnchorCommand(command: command)
                        }
                    }
                },
                trailing: { StepMark(mark: steps.registered, setUp: setUp) })
            ListRow(
                title: { Phrase(SignedConfirmationWords.tryTitle, .itemTitle) },
                detail: { Phrase(SignedConfirmationWords.tryDetail, .itemDetail) },
                trailing: { StepMark(mark: steps.tried, setUp: setUp) })
        }
        if let problem = steps.problem {
            KeyProblemLines(problem: problem, setUp: setUp)
        }
        if let emptying = steps.emptyAnchor {
            VStack(alignment: .leading, spacing: Space.blocks) {
                Phrase(SignedConfirmationWords.anchorStranded, .note)
                Phrase(SignedConfirmationWords.emptyHow, .note)
                AnchorCommand(command: emptying.command)
                ActButton(
                    SignedConfirmationWords.ranIt, kind: .line,
                    state: emptying.sending ? .sending : .ready
                ) {
                    Task { await setUp?.ranRemoval() }
                }
            }
        }
        RowGroup(SignedConfirmationWords.changesLabel) {
            ListRow(
                title: { Phrase(SignedConfirmationWords.onlySignatureTitle, .itemTitle) },
                detail: { Phrase(SignedConfirmationWords.onlySignatureDetail, .itemDetail) })
            ListRow(
                title: { Phrase(SignedConfirmationWords.newMacTitle, .itemTitle) },
                detail: { Phrase(SignedConfirmationWords.newMacDetail, .itemDetail) })
            DoesNotStopRow()
        }
        switch steps.start {
        case .setUp(let sending):
            ActButton(
                SignedConfirmationWords.setUp, kind: .ink, state: sending ? .sending : .ready
            ) {
                Task { await setUp?.start() }
            }
        case .cannotMakeKey:
            Phrase(SignedConfirmationWords.cannotMakeKey, .note)
        case nil:
            EmptyView()
        }
    }
}

/// The mark at the right of a step.
private struct StepMark: View {
    let mark: KeyStepMark
    let setUp: KeySetUp?

    var body: some View {
        switch mark {
        case .none:
            EmptyView()
        case .working:
            Dot(.work)
        case .made:
            Outcome(.pass, SignedConfirmationWords.made)
        case .waitingForMacOS:
            Phrase(SignedConfirmationWords.waitingForMacOS, .said)
        case .next:
            TextLink(SignedConfirmationWords.next) {
                Task { await setUp?.tryKey() }
            }
        }
    }
}

/// Every enrolled key, the notice of the last one set up, the ways to
/// replace and remove it, and its limits.
private struct KeysInUseView: View {
    let keys: KeysInUse
    let setUp: KeySetUp?
    let context: ScreenContext

    var body: some View {
        RowGroup(SignedConfirmationWords.keysLabel) {
            ForEach(keys.keys.indices, id: \.self) { index in
                KeyRowView(row: keys.keys[index])
            }
            if let notice = keys.notice {
                ListRow(
                    title: { Phrase(SignedConfirmationWords.noticeTitle, .itemTitle) },
                    detail: {
                        VStack(alignment: .leading, spacing: Space.inControl) {
                            MarkedTextView(
                                notice.text, role: .itemDetail,
                                outsideLabel: ShellWords.fromOutside)
                            Phrase(notice.line, .itemDetail)
                        }
                    },
                    trailing: {
                        if context.opens(.notices) {
                            TextLink(SignedConfirmationWords.notices) {
                                context.navigation.open(.notices)
                            }
                        }
                    })
            }
        }
        RowGroup(SignedConfirmationWords.ifYouNeedLabel) {
            ListRow(
                title: { Phrase(SignedConfirmationWords.replaceTitle, .itemTitle) },
                detail: { Phrase(SignedConfirmationWords.replaceDetail, .itemDetail) },
                trailing: {
                    TextLink(SignedConfirmationWords.replace) {
                        Task { await setUp?.start() }
                    }
                })
            ListRow(
                title: { Phrase(SignedConfirmationWords.removeTitle, .itemTitle) },
                detail: { Phrase(SignedConfirmationWords.removeDetail, .itemDetail) },
                trailing: {
                    if keys.removal == nil {
                        TextLink(SignedConfirmationWords.remove) { setUp?.showRemoval() }
                    }
                })
        }
        if let removal = keys.removal {
            VStack(alignment: .leading, spacing: Space.blocks) {
                Phrase(SignedConfirmationWords.removeHow, .note)
                ForEach(keys.removeCommands, id: \.self) { command in
                    AnchorCommand(command: command)
                }
                ActButton(
                    SignedConfirmationWords.ranIt, kind: .line,
                    state: removal.sending ? .sending : .ready
                ) {
                    Task { await setUp?.ranRemoval() }
                }
            }
        }
        if let problem = keys.problem {
            KeyProblemLines(problem: problem, setUp: setUp)
        }
        RowGroup(SignedConfirmationWords.limitsLabel) {
            DoesNotStopRow()
        }
    }
}

/// One enrolled key: its name, when it was set up and used, and whether it
/// is the one this Mac signs with.
private struct KeyRowView: View {
    let row: KeyRow

    var body: some View {
        ListRow(
            title: { KeyName(name: row.shortName, role: .itemTitle) },
            detail: { Phrase(row.line, .itemDetail) },
            trailing: {
                if row.onThisMac {
                    Outcome(.pass, SignedConfirmationWords.inUse)
                } else {
                    Phrase(SignedConfirmationWords.notOnThisMac, .said)
                }
            })
    }
}

/// "Key 4f2a 91c7": the app's word, then the name the service or the port
/// gave.
private struct KeyName: View {
    let name: RecordText
    let role: TextRole

    var body: some View {
        HStack(spacing: 0) {
            Phrase(SignedConfirmationWords.key + " ", role)
            RecordTextView(name, role: role)
        }
    }
}

/// The row both lists end with: what the signature does not stop.
private struct DoesNotStopRow: View {
    var body: some View {
        ListRow(
            title: { Phrase(SignedConfirmationWords.doesNotStopTitle, .itemTitle) },
            detail: { Phrase(SignedConfirmationWords.doesNotStopDetail, .itemDetail) })
    }
}

/// Why the set-up stopped, or how its last act ended, with the presses that
/// send it again.
private struct KeyProblemLines: View {
    let problem: KeyProblem
    let setUp: KeySetUp?

    var body: some View {
        switch problem {
        case .setUp(let reason):
            SetUpProblemLines(reason: reason, setUp: setUp)
        case .act(let act, let after):
            ActAfterLines(after, drawing: [.pressAgain, .tryAgain, .seeWhatWasSaved]) { offer in
                switch offer {
                case .pressAgain: Task { await setUp?.pressAgain(act) }
                case .tryAgain: Task { await setUp?.tryAgain(act) }
                case .seeWhatWasSaved: setUp?.seeWhatWasSaved(act)
                case .openWorkingChat: break
                }
            }
        }
    }
}

/// The set-up's own reason, with the service's words where it gave some.
private struct SetUpProblemLines: View {
    let reason: KeySetUpProblem
    let setUp: KeySetUp?

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            switch reason {
            case .cannotMakeKey:
                Phrase(SignedConfirmationWords.cannotMakeKey, .note)
            case .twoKeysHeld:
                Phrase(SignedConfirmationWords.twoKeys, .note)
            case .otherKey:
                Phrase(SignedConfirmationWords.otherKey, .note)
            case .cannotSign:
                Phrase(SignedConfirmationWords.cannotSign, .note)
            case .notAnchored(let message):
                Phrase(SignedConfirmationWords.notAnchored, .note)
                ServiceWords(message: message)
            case .proofRefused(let message):
                ServiceWords(message: message)
                TextLink(SignedConfirmationWords.tryAgain) {
                    Task { await setUp?.pressAgain(.enroll) }
                }
            case .tryGone(let message):
                ServiceWords(message: message)
            }
        }
    }
}

/// The service's message, when it gave one, as text the app did not write.
private struct ServiceWords: View {
    let message: MarkedText?

    var body: some View {
        if let message {
            MarkedTextView(message, role: .note, outsideLabel: ShellWords.fromOutside)
        }
    }
}

/// The keys are not read yet: nothing while the read is on its way, and a
/// way to send it again when it failed.
private struct KeysNotRead: View {
    let source: Source

    var body: some View {
        let read: ReadState<InTheStore> = source.loader.state(Calls.keyList, KeyListParams())
        if case .failed = read {
            VStack(alignment: .leading, spacing: Space.related) {
                Phrase(ReadWords.couldNotRead, .note)
                TextLink(ReadWords.tryAgain) {
                    Task { await source.loader.tryAgain(Calls.keyList, KeyListParams()) }
                }
            }
        }
    }
}

/// A command for Terminal, as it will run, with the control that copies it
/// to this Mac's clipboard only. The control says "Copied" for a moment once
/// the clipboard took the command: a press that changed nothing on the page
/// read as a press that did nothing.
private struct AnchorCommand: View {
    let command: String
    /// Whether the control says "Copied".
    @State private var copied = false

    var body: some View {
        HStack(alignment: .top, spacing: Space.blocks) {
            Text(verbatim: command)
                .role(.exact)
                .textSelection(.enabled)
                .frame(maxWidth: .infinity, alignment: .leading)
            Button {
                copied = copyForThisMacOnly(command, to: NSPasteboard.general)
            } label: {
                let words = copied ? SignedConfirmationWords.copied : SignedConfirmationWords.copy
                Text(verbatim: words.text)
            }
            .buttonStyle(.canvas(.line, height: .small))
            .task(id: copied) {
                guard copied else { return }
                // The sleep fails only when the page goes, and then the
                // words go with it.
                try? await Task.sleep(for: .seconds(2))
                copied = false
            }
        }
    }
}
