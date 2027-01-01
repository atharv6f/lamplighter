// The open comments over an artifact's page: the button and the field for a new
// one right at what it is on, one open card there, and a small mark at the
// page's edge for each folded one.

import AppKit
import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The comments over an artifact's page.
struct CommentsOverPage: View {
    let beside: CommentedArtifact
    let context: ScreenContext
    /// The size of what is open: the card, or the field.
    @State private var size = CGSize.zero

    private static let width: CGFloat = 300
    /// A folded comment, with the room to the next one.
    private static let foldedHeight: CGFloat = 34

    var body: some View {
        let comments = beside.comments
        GeometryReader { room in
            if !comments.areHidden { folded(in: room.size) }
            if let place = beside.placeOfButton { button(at: place, in: room.size) }
            if comments.isWriting, beside.pressed != nil {
                NewCommentField(comments: comments, on: beside.pressed)
                    .id(comments.timesOpened)
                    .modifier(KeepsThePointer(beside: beside))
                    .modifier(At(beside.placeToWrite, size: $size, room: roomForOpen(room.size)))
            } else if let card = beside.cards.cards.first(where: { $0.id == comments.opened }) {
                CommentCardView(card: card, comments: comments, context: context)
                    .id(card.id)
                    .modifier(KeepsThePointer(beside: beside))
                    .modifier(
                        At(beside.place(of: card.id), size: $size, room: roomForOpen(room.size))
                    )
            }
        }
    }

    /// Where what is open can stand: beside the folded marks and never on them.
    private func roomForOpen(_ room: CGSize) -> CGSize {
        let hasFolded = beside.cards.cards.contains { $0.id != beside.comments.opened }
        guard hasFolded, !beside.comments.areHidden else { return room }
        let marks = FoldedComment.side + 2 * Space.related
        return CGSize(width: max(room.width - marks, 0), height: room.height)
    }

    private func folded(in room: CGSize) -> some View {
        let cards = beside.cards.cards.filter { $0.id != beside.comments.opened }
        let tops = FoldedPlaces.tops(
            cards.map { beside.place(of: $0.id) }, each: Self.foldedHeight, in: room.height)
        return ForEach(Array(zip(cards, tops)), id: \.0.id) { card, top in
            if let top {
                FoldedComment(card: card, now: context.now) { beside.comments.open(card.id) }
                    .offset(x: room.width - FoldedComment.side - Space.related, y: top)
            }
        }
    }

    /// On the upper right corner of what it is for, so that the pointer gets to
    /// it without leaving that.
    private func button(at place: PlaceInPage, in room: CGSize) -> some View {
        let side = FoldedComment.side
        return RoundCommentButton(CommentWords.comment, action: beside.write) {
            IconView(.talk, size: .size15).foregroundStyle(Palette.teal)
        }
        .onHover { beside.isOnButton = $0 }
        .offset(
            x: min(max(place.right - side / 2, 0), room.width - 2 * side - Space.blocks),
            y: min(max(place.top - side / 2, 0), room.height - side))
    }

    /// Puts what is open right under its place in the page.
    private struct At: ViewModifier {
        let place: PlaceInPage?
        @Binding var size: CGSize
        let room: CGSize

        init(_ place: PlaceInPage?, size: Binding<CGSize>, room: CGSize) {
            self.place = place
            _size = size
            self.room = room
        }

        func body(content: Content) -> some View {
            // What isn't in the page has its card at the upper right, where its
            // folded mark was.
            let edge = room.width - CommentsOverPage.width - Space.blocks
            let place = place?.card(
                width: size.width, height: size.height,
                in: (Double(room.width), Double(room.height)))
            content
                .frame(width: min(CommentsOverPage.width, room.width))
                .onGeometryChange(for: CGSize.self, of: \.size) { size = $0 }
                .offset(
                    x: place.map { CGFloat($0.left) } ?? max(edge, 0),
                    y: place.map { CGFloat($0.top) } ?? Space.blocks)
        }
    }
}

/// Tells the page when the pointer is on what stands over it.
private struct KeepsThePointer: ViewModifier {
    let beside: CommentedArtifact

    func body(content: Content) -> some View {
        content
            .onHover { beside.isOnCard = $0 }
            // What closes under the pointer never says that the pointer left.
            .onDisappear { beside.isOnCard = false }
    }
}

/// The round look of what stands over the page and opens a comment.
private struct RoundCommentButton<Mark: View>: View {
    let words: AppWords
    let action: () -> Void
    let mark: Mark

    init(_ words: AppWords, action: @escaping () -> Void, @ViewBuilder mark: () -> Mark) {
        self.words = words
        self.action = action
        self.mark = mark()
    }

    var body: some View {
        Button(action: action) {
            mark.frame(width: FoldedComment.side, height: FoldedComment.side)
                .contentShape(Circle())
        }
        .buttonStyle(.press(.mark(radius: FoldedComment.side / 2)))
        .background(Circle().fill(Palette.sheet).dropShadow(.card))
        .overlay(Circle().strokeBorder(Palette.line).allowsHitTesting(false))
        .accessibilityLabel(Text(verbatim: words.text))
        .help(Text(verbatim: words.text))
    }
}

/// A folded comment: a round mark that says where it stands, and opens it.
private struct FoldedComment: View {
    static let side: CGFloat = 28

    let card: CommentCard
    let now: @MainActor () -> Date
    let open: () -> Void

    var body: some View {
        RoundCommentButton(CommentWords.unfold, action: open) {
            switch card.state {
            case .working where card.onItsWay == nil || card.onItsWay == .sending:
                // It is drawn for a card, twice as wide as a mark has room for.
                Spinner(now: now).scaleEffect(0.5).frame(width: 14, height: 14)
            case .asks, .working:
                IconView(.talk, size: .size15).foregroundStyle(Palette.amber)
            case .done:
                IconView(.check, size: .size14).foregroundStyle(Palette.teal)
            }
        }
        .accessibilityValue(Text(verbatim: card.stands.text))
    }
}

/// The field at the part pressed.
private struct NewCommentField: View {
    let comments: ChatComments
    let part: PressedPart?
    @FocusState private var focused: Bool
    @State private var hasBegun = false

    init(comments: ChatComments, on part: PressedPart?) {
        self.comments = comments
        self.part = part
    }

    var body: some View {
        @Bindable var comments = comments
        VStack(alignment: .leading, spacing: Space.related) {
            // The page can choose other words than those the owner sees marked.
            if let words = part?.goesAlong { RecordTextView(words, role: .note).lineLimit(3) }
            FieldWithSend(
                CommentWords.comment, prompt: CommentWords.commentPrompt, text: $comments.draft,
                focus: $focused
            ) {
                Task { await comments.sendFromThere() }
            }
            .takesTheKeyboard($focused)
            .onChange(of: focused) { if focused { goOnFromTheEnd() } }
            .onExitCommand { comments.letGo() }
            if let refused = comments.refusedThere {
                ActAfterLines(refused, drawing: []) { _ in }
            }
        }
        .commentCard()
        // What is typed now is this comment, and no message.
        .takesTheKeyboardFromTheComposer()
        .accessibilityElement(children: .contain)
    }

    /// The Mac selects all of a field that gets the keyboard, and the next letter
    /// would take the place of what was left in it. A later click places the
    /// cursor itself.
    private func goOnFromTheEnd() {
        guard !hasBegun else { return }
        hasBegun = true
        // The Mac selects it in the same turn.
        Task { @MainActor in
            guard let field = NSApp.keyWindow?.firstResponder as? NSTextView,
                field.string == comments.draft
            else { return }
            field.setSelectedRange(NSRange(location: (field.string as NSString).length, length: 0))
        }
    }
}

/// A field that grows with what is typed, with the round button that sends it.
private struct FieldWithSend: View {
    let words: AppWords
    let prompt: AppWords
    @Binding var text: String
    let focus: FocusState<Bool>.Binding
    let send: () -> Void

    init(
        _ words: AppWords, prompt: AppWords, text: Binding<String>,
        focus: FocusState<Bool>.Binding, send: @escaping () -> Void
    ) {
        self.words = words
        self.prompt = prompt
        _text = text
        self.focus = focus
        self.send = send
    }

    var body: some View {
        HStack(alignment: .bottom, spacing: Space.related) {
            TextField(text: $text, prompt: Text(verbatim: ""), axis: .vertical) {
                Text(verbatim: words.text)
            }
            .accessibilityLabel(Text(verbatim: words.text))
            .lineLimit(1...8)
            .fieldLook()
            .emptyWords(prompt, isEmpty: text.isEmpty)
            // The field alone. Asked for by field and button together, the
            // keyboard could go to the button, and the first space typed would
            // send what was left in the field.
            .focused(focus)
            .onSubmit(send)
            SendButton(.send, ChatWords.send, tip: ActWords.sendTip, action: send)
                .disabled(!text.contains { !$0.isWhitespace })
                // As high as a field of one line, so the two stand level.
                .frame(height: 40)
        }
    }
}

/// One comment: what was said, and what the owner can do now.
private struct CommentCardView: View {
    let card: CommentCard
    let comments: ChatComments
    let context: ScreenContext
    @FocusState private var focused: Bool
    @FocusState private var isReplying: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            ForEach(card.lines, id: \.number, content: line)
            if card.state == .working { working }
            if comments.question?.card.id == card.id {
                LaterChangeQuestion(comments: comments).disabled(isBusy)
            } else if card.state != .working {
                FieldWithSend(
                    CommentWords.reply, prompt: CommentWords.reply, text: reply,
                    focus: $isReplying
                ) {
                    Task { await comments.reply(card) }
                }
                .disabled(isBusy)
            }
            if card.onItsWay == nil { foot }
            if let problem = comments.problems[card.id] {
                ActAfterLines(problem, drawing: []) { _ in }
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        // The cross stands over the first line, which leaves it room.
        .overlay(alignment: .topTrailing) {
            IconButton(.close, CommentWords.fold, size: .small) { comments.fold() }
                .offset(x: Space.related, y: -Space.related)
        }
        .commentCard()
        // Escape folds it, also before anything in it has the keyboard.
        .focusable()
        .focusEffectDisabled()
        .focused($focused)
        .takesTheKeyboard($focused)
        .onExitCommand { comments.fold() }
        .takesTheKeyboardFromTheComposer()
        .accessibilityElement(children: .contain)
    }

    /// Whether it takes no press now, but to fold or to delete it.
    private var isBusy: Bool { comments.busy.contains(card.id) || !comments.canWrite }

    @ViewBuilder private func line(_ line: CommentLine) -> some View {
        let words = MarkedTextView(
            line.text, role: .commentText, outsideLabel: ShellWords.fromOutside)
        if line.by == .you {
            words
                .padding(.vertical, Space.related)
                .padding(.horizontal, Space.blocks)
                .background(RoundedRectangle(cornerRadius: Radius.card).fill(Palette.bubble))
                .padding(.trailing, line.number == card.lines.first?.number ? Space.cards : 0)
                .accessibilityLabel(Text(verbatim: CommentWords.you.text))
                .accessibilityValue(Text(verbatim: line.text.text))
        } else {
            words
                .accessibilityLabel(Text(verbatim: CommentWords.lamplighter.text))
                .accessibilityValue(Text(verbatim: line.text.text))
        }
    }

    @ViewBuilder private var working: some View {
        switch card.onItsWay {
        case .sending: Phrase(ChatWords.sending, .note)
        case .notConfirmed, .notSaved:
            HStack(spacing: Space.blocks) {
                Phrase(
                    card.onItsWay == .notSaved ? CommentWords.notSaved : ActWords.notConfirmed,
                    .note)
                TextLink(ActWords.offer(.tryAgain)) {
                    Task { await comments.tryAgain(card.id) }
                }
            }
        case nil: CommentWorking(comment: card.id, context: context)
        }
    }

    private var foot: some View {
        HStack(spacing: Space.inCard) {
            if card.state != .working, comments.question?.card.id != card.id {
                Group {
                    if card.changed {
                        TextLink(CommentWords.keep) { Task { await comments.keep(card) } }
                        TextLink(CommentWords.undo) { Task { await comments.undo(card) } }
                    } else {
                        TextLink(CommentWords.settled) { Task { await comments.keep(card) } }
                    }
                }
                .disabled(isBusy)
            }
            Spacer(minLength: 0)
            if context.canDelete(by: Calls.artifactCommentDelete), let said = card.lines.first {
                IconButton(.delete, DeletingWords.delete, size: .small) {
                    context.askToDelete(comment: card.id, saying: said.text)
                }
            }
        }
    }

    /// The chat holds it, since a card is drawn anew each time it opens.
    private var reply: Binding<String> {
        Binding(
            get: { comments.replies[card.id] ?? "" }, set: { comments.replies[card.id] = $0 })
    }
}

/// Before an Undo that would lose a later change in the same place.
struct LaterChangeQuestion: View {
    let comments: ChatComments

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            Phrase(CommentWords.changedAfter, .commentText)
            HStack(spacing: Space.inCard) {
                TextLink(CommentWords.undoToo) { Task { await comments.undoBoth() } }
                TextLink(CommentWords.leaveIt) { comments.leaveIt() }
            }
        }
    }
}

/// The button over an artifact that has comments: it takes them out of the
/// page's way, and keeps or undoes all that are done.
struct CommentsMenu: View {
    let beside: CommentedArtifact
    @State private var open = false

    var body: some View {
        let cards = beside.cards
        if !cards.cards.isEmpty {
            IconButton(.messages, CommentWords.comments) { open.toggle() }
                .overlay(alignment: .topTrailing) {
                    if open { menu(cards.done).fixedSize().offset(y: 40) }
                }
        }
    }

    private func menu(_ done: [CommentCard]) -> some View {
        let comments = beside.comments
        return PageMenu(close: { open = false }) {
            MenuEntry(comments.areHidden ? CommentWords.showAll : CommentWords.hideAll) {
                open = false
                comments.hide(!comments.areHidden)
            }
            if done.count > 1, comments.canWrite {
                MenuEntry(CommentWords.keepAll) {
                    open = false
                    Task { await comments.keepAll(done) }
                }
                MenuEntry(CommentWords.undoAll) {
                    open = false
                    Task { await comments.undoAll(done) }
                }
            }
        }
    }
}

extension View {
    /// The look of a card over a page.
    func commentCard() -> some View {
        padding(Space.inCard)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(
                RoundedRectangle(cornerRadius: Radius.large).fill(Palette.sheet).dropShadow(.card)
            )
            .overlay(
                RoundedRectangle(cornerRadius: Radius.large)
                    .strokeBorder(Palette.line)
                    .allowsHitTesting(false))
    }
}

extension TextRole {
    /// What was said in a comment.
    fileprivate static let commentText = TextRole(.body, Palette.ink)
}
