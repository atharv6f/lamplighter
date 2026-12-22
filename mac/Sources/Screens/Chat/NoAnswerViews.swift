// What a chat says when a model gives no answer: under the service's words,
// what the owner can do about it, and above the message box, the model that
// is still downloading.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

extension ChatViews {
    /// The note while a chat waits for its model to download.
    @MainActor static let modelWait = PartViewLine(line: ChatRoutes.modelWait) { context in
        AnyView(ModelWaitPart(context: context))
    }
}

/// The controls under a run that got no answer.
struct NoAnswerActions: View {
    let ended: NoAnswer
    let chat: OpenChat
    let context: ScreenContext
    @State private var notOpened = false
    @Environment(\.webPageOpener) private var opener
    @Environment(\.ground) private var ground

    var body: some View {
        if let offers = context.source.offers(for: ended, in: chat.session) {
            VStack(alignment: .leading, spacing: Space.blocks) {
                if let paid = offers.paid {
                    sentOut(paid)
                    HStack(spacing: Space.related) {
                        press(NoAnswerWords.notNow) { chat.leave(ended.run) }
                        tryAgain
                        use(paid.model) { await chat.privacy.usePaidModel(for: ended.run) }
                            .disabled(chat.privacy.set == nil)
                    }
                } else {
                    HStack(spacing: Space.related) {
                        if let page = offers.creditPage { addCredit(page, offers.creditWords) }
                        if offers.changeModel, context.opens(.settings(.models)) {
                            press(NoAnswerWords.changeModel) {
                                context.navigation.open(.settings(.models))
                            }
                        }
                        if offers.tryAgain { tryAgain }
                        if let standard = offers.standard {
                            use(standard) {
                                await chat.privacy.useStandardModel(
                                    of: chat.model, for: ended.run)
                            }
                            .disabled(chat.model.set == nil)
                        }
                    }
                }
                if notOpened { Phrase(NoAnswerWords.notOpened, TextRole.note.on(ground)) }
            }
        }
    }

    private func press(_ words: AppWords, _ action: @escaping () -> Void) -> some View {
        Button(words.text, action: action).buttonStyle(.canvas(.line, height: .small))
    }

    private var tryAgain: some View {
        press(NoAnswerWords.tryAgain) { Task { await chat.privacy.askAgain(ended.run) } }
            .disabled(chat.privacy.again == nil)
    }

    private func addCredit(_ page: String, _ words: AppWords) -> some View {
        Button(words.text) {
            // A picture has no opener: there the press does nothing.
            guard let opener else { return }
            Task { notOpened = await !opener.open(page) }
        }
        .buttonStyle(.canvas(.ink, height: .small))
    }

    /// The press that lets another model answer. For a private chat's paid
    /// one it turns Private off, so the line above says where the chat goes.
    private func use(_ model: RecordText, _ action: @escaping () async -> Void) -> some View {
        Button {
            Task { await action() }
        } label: {
            HStack(spacing: 0) {
                Phrase(NoAnswerWords.use, .pairValue)
                RecordTextView(model, role: .pairValue)
            }
            .lineLimit(1)
        }
        .buttonStyle(.canvas(.line, height: .small))
    }

    private func sentOut(_ paid: PrivateOff) -> some View {
        let role = TextRole.notice.on(ground)
        return HStack(spacing: 0) {
            Phrase(NoAnswerWords.ifYouUse, role)
            RecordTextView(paid.model, role: role)
            AccountLineView(NoAnswerWords.isSent(to: paid.account), role: role)
        }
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
