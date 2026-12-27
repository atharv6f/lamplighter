// What a chat says over the message box when a model gives no answer: why, with
// what the owner can do about it, or the model that is still downloading.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

extension ChatViews {
    /// What came of asking for an answer again.
    @MainActor static let askedAgain = PartViewLine(line: ChatRoutes.askedAgain) { context in
        AnyView(AskedAgainPart(context: context))
    }
    /// The note while a chat waits for its model to download.
    @MainActor static let modelWait = PartViewLine(line: ChatRoutes.modelWait) { context in
        AnyView(ModelWaitPart(context: context))
    }
}

/// Over the message box when the newest run got no answer: why, and what the
/// owner can do about it.
struct NoAnswerCard: View {
    let notice: NoticeRow
    let ended: NoAnswer
    let chat: OpenChat
    let context: ScreenContext
    @State private var notOpened = false
    @Environment(\.webPageOpener) private var opener

    var body: some View {
        let offers = context.source.offers(for: ended, in: chat.session)
        ComposerNote {
            HStack(alignment: .firstTextBaseline, spacing: Space.related) {
                Dot(.needs)
                // One plain text, so the dot stands on the line of its first words.
                MarkedTextView(
                    inRow: notice.text, role: .itemTitle, outsideLabel: ShellWords.fromOutside)
            }
            if let paid = offers?.other?.sentTo { sentOut(paid) }
            if notOpened { Phrase(NoAnswerWords.notOpened, .note) }
            if let entry = context.source.store.attention.first(where: { $0.run == ended.run }) {
                HStack(spacing: Space.blocks) {
                    LaterPress(entry: entry, context: context)
                    DonePress(run: ended.run)
                }
            }
        } actions: {
            if let offers { presses(offers) }
        }
    }

    @ViewBuilder private func presses(_ offers: NoAnswerOffers) -> some View {
        if let other = offers.other, other.sentTo != nil {
            press(NoAnswerWords.notNow) { chat.leave(ended.run) }
            tryAgain
            use(other)
        } else {
            if let page = offers.creditPage { addCredit(page, offers.creditWords) }
            if offers.changeModel, context.opens(.settings(.models)) {
                press(NoAnswerWords.changeModel) {
                    context.navigation.open(.settings(.models))
                }
            }
            tryAgain
            if let other = offers.other { use(other) }
        }
    }

    private func press(_ words: AppWords, _ action: @escaping () -> Void) -> some View {
        Button(words.text, action: action).buttonStyle(.canvas(.line, height: .small))
    }

    private var tryAgain: some View {
        press(NoAnswerWords.tryAgain) { Task { await chat.afterNoAnswer.askAgain(ended.run) } }
            .disabled(chat.afterNoAnswer.again == nil)
    }

    private func addCredit(_ page: String, _ words: AppWords) -> some View {
        Button(words.text) {
            // A picture has no opener: there the press does nothing.
            guard let opener else { return }
            Task { notOpened = await !opener.open(page) }
        }
        .buttonStyle(.canvas(.ink, height: .small))
    }

    /// The press that lets another model answer. For a paid one in a chat on
    /// this Mac, the line above says where the chat goes.
    private func use(_ other: OtherModel) -> some View {
        Button {
            Task { await chat.afterNoAnswer.use(other, for: ended.run) }
        } label: {
            HStack(spacing: 0) {
                Phrase(NoAnswerWords.use, .pairValue)
                RecordTextView(other.model, role: .pairValue)
            }
            .lineLimit(1)
        }
        .buttonStyle(.canvas(.line, height: .small))
        .disabled(chat.model.set == nil)
    }

    private func sentOut(_ paid: PaidModel) -> some View {
        // One text, so it wraps as one.
        Text(
            AttributedString(NoAnswerWords.ifYouUse.text) + RecordTextView.drawn(paid.model)
                + AccountLineView.drawn(NoAnswerWords.isSent(to: paid))
        )
        .role(.note)
    }
}

/// Above the message box while the chat waits for its model to download.
private struct ModelWaitPart: View {
    let context: ScreenContext
    @Environment(\.chatPart) private var part

    var body: some View {
        if let part, let wait = context.source.modelWait(of: part.session) {
            ComposerNote {
                HStack(spacing: 0) {
                    Phrase(ModelWaitWords.downloading, .itemTitle)
                    RecordTextView(wait.name, role: .itemTitle)
                }
                Phrase(wait.words, .note)
            } actions: {
            }
        }
    }
}

/// Above the message box: why asking for an answer again didn't go through.
private struct AskedAgainPart: View {
    let context: ScreenContext
    @Environment(\.chatPart) private var part

    var body: some View {
        if let again = part?.chat.afterNoAnswer.again {
            SettingsActAfter(
                control: again, zone: context.zone, confirm: { await again.pressConfirming() })
        }
    }
}
