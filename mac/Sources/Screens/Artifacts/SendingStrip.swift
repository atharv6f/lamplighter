// The strip over an artifact's page while a copy is on its way out: what is
// missing, the question of the copy, and where the copy is.

import AppKit
import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// What the list of changes is worked out from.
private struct Looked: Equatable {
    let copies: [SendId]
    /// Another once changes were settled, when another copy may have some too.
    let files: [SentFile?]
    let version: Int
}

/// The step of a send, over the page of the artifact.
struct SendingStrip: View {
    let shown: ShownArtifact
    let sending: ArtifactSending
    /// The kinds of file it can be saved as, for the Mac's own email app.
    let files: [ArtifactFileKind]
    let back: ComingBack
    let context: ScreenContext
    /// Shows the page anew, once changes were taken in.
    let changed: () async -> Void
    @Environment(\.chatParts) private var plugged
    @State private var asks = QuestionAsks()
    @State private var undo: SentUndo

    /// The least width a question's card is laid out at. SwiftUI finds the
    /// window's least size by offering no width, and a card would then be one
    /// letter to a line.
    private static let leastWidth: CGFloat = 340

    init(
        shown: ShownArtifact, sending: ArtifactSending, back: ComingBack,
        files: [ArtifactFileKind], context: ScreenContext, changed: @escaping () async -> Void
    ) {
        self.back = back
        self.changed = changed
        self.shown = shown
        self.sending = sending
        self.files = files
        self.context = context
        _undo = State(initialValue: SentUndo(loader: context.source.loader, acts: context.acts))
    }

    var body: some View {
        let store = context.source.store
        VStack(alignment: .leading, spacing: 0) {
            let step = sending.step(asked: questionsAskedNow(store, now: context.now()))
            if step != nil || cameBack != nil {
                VStack(alignment: .leading, spacing: Space.related) { lines(step) }
                    .frame(minWidth: Self.leastWidth, maxWidth: .infinity, alignment: .leading)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(.vertical, Space.related)
                    .padding(.leading, Space.parts)
                    .padding(.trailing, Space.cards)
                    .overlay(alignment: .bottom) {
                        Rectangle().fill(Palette.line).frame(height: 1)
                    }
            }
        }
        .environment(\.mostBoxHeight, NeedCard.mostBoxHeight)
        // The room over a chat's message box says nothing about this panel. A box
        // that waited to measure it would stay at its least height.
        .environment(\.mostChatFoot, nil)
        .background {
            // Held also while there is no step, by which the first one is known.
            Color.clear
                .holdingRead(Calls.artifactSends, sending.read, in: context.source.loader)
                .holdingRead(
                    Calls.connectorList, ConnectorListParams(), in: context.source.loader)
        }
        .onChange(of: sending.accountsReady) { before, now in
            guard !now.subtracting(before).isEmpty else { return }
            Task { await sending.accountCame(version: shown.version) }
        }
        // Found once the copies are known, once one was sent, once the text here is
        // another, and when the owner comes back from the app they changed it in.
        .task(
            id: Looked(
                copies: sending.copies.map(\.id), files: sending.copies.map(\.file),
                version: shown.version)
        ) {
            await back.look(at: sending.copies)
        }
        .onReceive(
            NotificationCenter.default.publisher(for: NSApplication.didBecomeActiveNotification)
        ) { _ in
            Task { await back.look(at: sending.copies) }
        }
        // It may have been done while another tab was shown, where this view isn't told.
        .onChange(of: sending.copies, initial: true) { sending.tellThePage() }
        .onChange(of: sending.press?.state) { Task { await sending.pressChanged() } }
        .onChange(of: undo.putBack) { Task { await sending.readAgain() } }
    }

    /// The changes to a copy of the tab shown.
    private var cameBack: (copy: ArtifactSend, came: CameBack)? {
        guard case .changed(let copy, let came) = back.state,
            sending.copies.contains(where: { $0.id == copy.id })
        else { return nil }
        return (copy, came)
    }

    /// The changes that came back, unless the owner is sending just now.
    @ViewBuilder private func lines(_ step: SendStep?) -> some View {
        if let (copy, came) = cameBack, sending.placeHere == nil {
            CameBackView(
                copy: copy, came: came, back: back, zone: context.zone, now: context.now()
            ) {
                await sending.readAgain()
                await changed()
            }
        } else if let step {
            view(of: step)
            if sending.couldNotOpen { Phrase(SendOutWords.couldNotOpen, .notice) }
        }
    }

    @ViewBuilder private func view(of step: SendStep) -> some View {
        switch step {
        case .whoTo: SendWhoTo(sending: sending, version: shown.version)
        case .needsApp(let app):
            SendNeedsApp(app: app, sending: sending, inMail: inMail(app), context: context)
        case .pressed: pressed
        case .asking(let question):
            QuestionAsk(question: question, asks: asks, plugged: plugged, context: context)
        case .copy(let copy):
            SendLine(
                copy: copy, shown: shown, undo: undo, back: back, context: context,
                close: {
                    back.close()
                    sending.close(copy)
                })
        }
    }

    @ViewBuilder private var pressed: some View {
        // One that is done still has its file to open, or its line to read.
        if let press = sending.press, press.state != .done,
            press.state.isAtAnEnd || press.state == .notConfirmed
        {
            PageActAfter(
                control: press, tryAgain: { await sending.tryAgain() }, pressAgain: nil)
            if press.state == .ended(.notSent) { Phrase(ActWords.notRunning, .chatDetailText) }
            Button(SendOutWords.cancel.text, action: sending.leave)
                .buttonStyle(.canvas(.line, height: .small))
        } else {
            Phrase(SendOutWords.gettingReady, .chatDetailText)
        }
    }

    /// Opens an email with the file in the owner's own email app, where Gmail
    /// isn't connected. Nil for another app, which has nothing in its place.
    private func inMail(_ app: AppNeeded) -> (() async -> Bool)? {
        guard sending.place == .gmail, !sending.isProposal, let kind = files.first else {
            return nil
        }
        return {
            guard let file = await kind.make() else { return false }
            return openInMail(file, subject: shown.artifact.title)
        }
    }
}

/// Who an email goes to. The email itself is on its question's card.
private struct SendWhoTo: View {
    @Bindable var sending: ArtifactSending
    let version: Int
    @FocusState private var isFocused: Bool

    var body: some View {
        let words = SendOutWords.whoTo
        Phrase(words, .itemTitle).accessibilityHidden(true)
        TextField(text: $sending.typedPeople, prompt: Text(verbatim: "")) {
            Text(verbatim: words.text)
        }
        .fieldLook()
        .emptyWords(SendOutWords.whoToHint, isEmpty: sending.typedPeople.isEmpty)
        .accessibilityLabel(Text(verbatim: words.text))
        .focused($isFocused)
        .onSubmit(goOn)
        .onAppear { isFocused = true }
        FlowRow(spacing: Space.blocks, packedTo: .trailing) {
            Button(SendOutWords.cancel.text, action: sending.leave)
                .buttonStyle(.canvas(.line, height: .small))
            Button(SendOutWords.goOn.text, action: goOn)
                .buttonStyle(.canvas(.ink, height: .small))
                .disabled(!sending.hasPeople)
        }
    }

    private func goOn() {
        Task { await sending.goOn(toPeopleFor: version) }
    }
}

/// The app a copy needs, and connecting it. The copy goes on once it is.
private struct SendNeedsApp: View {
    let app: AppNeeded
    let sending: ArtifactSending
    /// Goes through the owner's own email app. Nil where there is no such way.
    let inMail: (() async -> Bool)?
    let context: ScreenContext
    @State private var isOpen = false
    @State private var couldNotOpen = false

    var body: some View {
        let listed = context.source.loader.state(Calls.connectorList, ConnectorListParams())
        let note = firstStepsNote(app.service, listed: listed)
        MemoryLineText(ConnectHereWords.notConnected(app), role: .itemTitle)
        if isOpen {
            ConnectHereView(app: app, job: nil, context: context, cancel: sending.leave)
        } else {
            if let note { Phrase(note, .note) }
            if couldNotOpen { Phrase(SendOutWords.noEmailApp, .note) }
            FlowRow(spacing: Space.blocks, packedTo: .trailing) {
                Button(SendOutWords.cancel.text, action: sending.leave)
                    .buttonStyle(.canvas(.line, height: .small))
                if let inMail {
                    Button(SendOutWords.useMail.text) {
                        Task {
                            couldNotOpen = await !inMail()
                            if !couldNotOpen { sending.leave() }
                        }
                    }
                    .buttonStyle(.canvas(.line, height: .small))
                }
                ConnectPress(line: ConnectHereWords.connect(app)) {
                    if note == nil {
                        isOpen = true
                    } else {
                        // Its first steps are too long to stand here.
                        context.navigation.open(.addAccount(service: app.service))
                    }
                }
            }
        }
    }
}

/// Where a copy is, with what can be done about it.
private struct SendLine: View {
    let copy: ArtifactSend
    let shown: ShownArtifact
    let undo: SentUndo
    let back: ComingBack
    let context: ScreenContext
    let close: () -> Void
    @Environment(\.webPageOpener) private var opener
    @State private var notOpened = false

    var body: some View {
        FoldingBar {
            MemoryLineText(
                SendOutWords.line(
                    copy, of: shown.type, now: context.now(), in: context.zone),
                role: .chatDetailText)
            buttons
            IconButton(.close, ChatWords.closePanel, action: close)
        }
        if copy.state == .sent, copy.version < shown.version, copy.place != .gmail,
            shown.type != .page
        {
            Phrase(SendOutWords.changedSince, .note)
        }
        if back.comesBack(copy) {
            if back.lookedInto == copy.id, back.state != .quiet {
                LookSaid(back: back)
            } else {
                Phrase(SendOutWords.comeBack, .note)
            }
        }
        if let why = copy.whyNot {
            MarkedTextView(why, role: .note, outsideLabel: ShellWords.fromOutside)
        }
        if notOpened { Phrase(TextWords.notOpened, .note) }
        if let effect = copy.effect {
            SentUndoAfter(effect: effect, undo: undo)
        }
    }

    private var buttons: some View {
        HStack(spacing: Space.blocks) {
            if back.comesBack(copy) {
                Button(SendOutWords.look.text) { Task { await back.look(into: copy) } }
                    .buttonStyle(.canvas(.line, height: .small))
                    .disabled(back.state == .looking)
            }
            if let effect = copy.effect, let session = copy.session, copy.canUndo {
                let may = context.state.maySend(
                    Calls.undoApply.row, offered: context.source.store.facts)
                if may.drawn {
                    Button(SentWords.undo.text) {
                        Task { await undo.press(effect, of: session) }
                    }
                    .buttonStyle(.canvas(.line, height: .small))
                    .disabled(!may.sends || !undo.takesPress)
                }
            }
            if copy.state == .sent, let link = copy.link, let opener {
                Button(SendOutWords.open.text) {
                    Task { notOpened = await !opener.open(link) }
                }
                .buttonStyle(.canvas(.line, height: .small))
            }
        }
        .fixedSize()
    }
}
