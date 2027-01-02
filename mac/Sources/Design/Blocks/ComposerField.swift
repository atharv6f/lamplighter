// The composer's field, drawn with AppKit's own text view, because SwiftUI's
// text field cannot turn off the Mac's automatic replacements or refuse a
// dropped file. What is sent must be what was typed: no curled quotes, no
// dashes, no corrected spelling, no text from a dropped file, and a paste
// reduced to its plain text. The writing tools are off too, since they could
// hand a chat's words to a system service at one gesture. Return sends;
// Shift-Return makes a new line.

import AppKit
import SwiftUI
import Words

/// The field in the composer: AppKit's text view with every automatic
/// change off, its words bound to the composer's draft.
struct ComposerField: NSViewRepresentable {
    let name: AppWords
    @Binding var text: String
    let colour: Color
    let onReturn: () -> Void

    func makeCoordinator() -> Coordinator {
        Coordinator(text: $text)
    }

    /// The text view inside a scroll view, so a draft longer than the
    /// field's eight lines scrolls and keeps the cursor's line in view.
    func makeNSView(context: Context) -> NSScrollView {
        // TextKit 1, whose layout lets the words stand in the middle of their
        // line, level with the prompt they replace.
        let view = PlainTextView(usingTextLayoutManager: false)
        view.setUpAsComposerField(style: Self.style)
        view.delegate = context.coordinator
        view.setAccessibilityLabel(name.text)
        view.takesKeyboard =
            context.environment.composerTakesTheKeyboard && !context.environment.isOnlyShown
        view.awaitsKeyboard = view.takesKeyboard
        view.opensBesideTheComposer =
            view.takesKeyboard && context.environment.boxOpensBesideTheComposer
        let scroll = NSScrollView()
        scroll.drawsBackground = false
        scroll.borderType = .noBorder
        scroll.hasVerticalScroller = true
        scroll.autohidesScrollers = true
        scroll.documentView = view
        return scroll
    }

    func updateNSView(_ scroll: NSScrollView, context: Context) {
        guard let view = scroll.documentView as? PlainTextView else { return }
        let cursor = context.environment.composerCursor
        context.coordinator.text = $text
        context.coordinator.cursor = cursor
        view.onReturn = onReturn
        view.filePaste = context.environment.composerFilePaste
        // On a page that is only shown, words typed here would go nowhere.
        let takesWords = context.environment.isEnabled && !context.environment.isOnlyShown
        view.isEditable = takesWords
        view.isSelectable = takesWords
        view.textColor = Palette.forAppKit(colour)
        view.insertionPointColor = Palette.forAppKit(colour)
        // The screen empties the draft after a send. Writing the same words
        // back while the owner types would move the cursor.
        if view.string != text {
            context.coordinator.write(text, in: view)
        }
        view.textPaste = context.environment.composerTextPaste
        view.marks(cursor?.marked ?? 0, leaving: cursor?.after ?? 0)
        view.marksAdded(context.environment.composerAddedWords)
        if view.awaitsKeyboard { view.takeAwaitedKeyboard() }
    }

    /// As tall as its lines, from one line up to eight.
    func sizeThatFits(_ proposal: ProposedViewSize, nsView scroll: NSScrollView, context: Context)
        -> CGSize?
    {
        guard let width = proposal.width, width.isFinite,
            let view = scroll.documentView as? PlainTextView
        else { return nil }
        let lines = min(max(view.lineCount(within: width), 1), 8)
        return CGSize(width: width, height: CGFloat(lines) * Self.style.lineHeight)
    }

    /// The canvas sets the composer's words at 15.5 points on 26.
    static let style = TextStyle.reading

    /// Carries what the owner types back to the composer's draft.
    @MainActor final class Coordinator: NSObject, NSTextViewDelegate {
        var text: Binding<String>
        var cursor: ComposerCursor?
        /// Whether the screen is writing the draft, which moves the cursor
        /// with nobody having moved it.
        private var writes = false
        /// The field's own, so what is forgotten here is no other field's.
        private let undo = UndoManager()

        init(text: Binding<String>) {
            self.text = text
        }

        func textDidChange(_ notification: Notification) {
            guard let view = notification.object as? NSTextView else { return }
            text.wrappedValue = view.string
            guard !writes, let view = view as? PlainTextView else { return }
            cursor?.typed(view.afterCursor)
        }

        /// AppKit tells this before the change of the words, when typing is
        /// what moved the cursor.
        func textViewDidChangeSelection(_ notification: Notification) {
            guard !writes, let view = notification.object as? PlainTextView else { return }
            cursor?.moved(view.afterCursor)
        }

        func undoManager(for view: NSTextView) -> UndoManager? { undo }

        /// The screen changed the draft: the field shows it, with the cursor
        /// where the screen says it is. Undo knows what was typed by its place
        /// in the draft before, so it would take out other words of this one.
        func write(_ draft: String, in view: PlainTextView) {
            writes = true
            defer { writes = false }
            view.breakUndoCoalescing()
            view.string = draft
            undo.removeAllActions()
            if let cursor { view.putCursor(leaving: cursor.after) }
        }
    }
}

/// How a composer takes a pasted image or file. The field itself takes only plain
/// text, so a screen whose messages may hold them hands this in.
public struct ComposerFilePaste {
    /// Whether what was copied is an image or a file rather than words.
    let holdsFile: @MainActor (NSPasteboard) -> Bool
    /// Takes it.
    let take: @MainActor (NSPasteboard) -> Void

    /// Makes it from its two parts.
    public init(
        holdsFile: @escaping @MainActor (NSPasteboard) -> Bool,
        take: @escaping @MainActor (NSPasteboard) -> Void
    ) {
        self.holdsFile = holdsFile
        self.take = take
    }
}

/// What takes a text pasted into a composer in place of the field, such as a
/// link that becomes a chip. It is a type of its own, since an environment
/// value that is a bare closure can redraw what reads it at every update.
public struct ComposerTextPaste {
    /// Takes it, and says whether it did.
    let take: @MainActor (String) -> Bool

    /// Makes it from what takes the text.
    public init(take: @escaping @MainActor (String) -> Bool) {
        self.take = take
    }
}

/// The cursor of a composer whose screen opens something for what is typed at
/// it, such as the list of an "@". A place is told by the characters after it.
public struct ComposerCursor {
    /// How many characters stand after it in the draft the screen holds.
    let after: Int
    /// How many characters before it are drawn marked.
    let marked: Int
    /// The owner typed: so many characters stand after the cursor now.
    let typed: @MainActor (Int) -> Void
    /// The owner moved it, and typed nothing.
    let moved: @MainActor (Int) -> Void

    /// Makes it from its parts.
    public init(
        after: Int, marked: Int, typed: @escaping @MainActor (Int) -> Void,
        moved: @escaping @MainActor (Int) -> Void
    ) {
        self.after = after
        self.marked = marked
        self.typed = typed
        self.moved = moved
    }
}

extension EnvironmentValues {
    /// How the composers inside take a pasted image or file. Nil: they take none.
    @Entry public var composerFilePaste: ComposerFilePaste? = nil

    /// What takes a text pasted into the composers inside. Nil: the field does.
    @Entry public var composerTextPaste: ComposerTextPaste? = nil

    /// The cursor of the composers inside. Nil: their screen doesn't follow it.
    @Entry public var composerCursor: ComposerCursor? = nil

    /// The words the owner added to a text that was there before, as ranges
    /// of UTF-16 units, which the composers inside draw marked.
    @Entry public var composerAddedWords: [Range<Int>] = []

    /// Whether the composers inside take the keyboard as they open.
    @Entry fileprivate var composerTakesTheKeyboard = false

    /// Whether the boxes inside open on a page that has its composer already.
    @Entry fileprivate var boxOpensBesideTheComposer = false

    /// Whether the page is only shown, as in the tour, and none of it is to be
    /// used: a composer inside then never takes the keyboard.
    @Entry public var isOnlyShown = false
}

extension View {
    /// The owner types in this page's composer as soon as it opens, with no
    /// click into it first. For a page opened to write on, and not for one
    /// that only has a composer under what the owner came to read.
    public func composerTakesTheKeyboard() -> some View {
        environment(\.composerTakesTheKeyboard, true)
    }

    /// The owner types in this box as soon as it opens, also when the page's
    /// composer has the keyboard, and in the composer again once it is gone.
    /// For a box that a press on the page opens, such as the one an earlier
    /// message is changed in.
    public func takesTheKeyboardWhileOpen() -> some View {
        composerTakesTheKeyboard().environment(\.boxOpensBesideTheComposer, true)
    }
}

/// AppKit's text view, taking plain text only and sending on Return.
final class PlainTextView: NSTextView {
    var onReturn: () -> Void = {}
    var filePaste: ComposerFilePaste?
    var textPaste: ComposerTextPaste?
    /// Whether the field takes the keyboard: once as its page opens, and once
    /// each time a menu or an image over the page closes.
    var takesKeyboard = false
    /// Whether it still has to.
    var awaitsKeyboard = false
    /// Whether the field is a box that a press opened beside the composer.
    var opensBesideTheComposer = false
    /// Whether it has had the keyboard since it opened.
    private var hasOpened = false
    /// What was copied. A test sets its own.
    var copied: NSPasteboard = .general
    /// Centres the words in their lines.
    private let centredLines = CentredLines()
    /// The keys held with the key just pressed. A test sets its own.
    var heldKeys: @MainActor () -> NSEvent.ModifierFlags = {
        NSApp.currentEvent?.modifierFlags ?? []
    }

    override func viewDidMoveToWindow() {
        super.viewDidMoveToWindow()
        if awaitsKeyboard { takeAwaitedKeyboard() }
    }

    /// A box beside the composer is going, and the owner goes on typing there.
    override func viewWillMove(toWindow newWindow: NSWindow?) {
        if newWindow == nil, opensBesideTheComposer { giveTheComposerTheKeyboard(in: window) }
        super.viewWillMove(toWindow: newWindow)
    }

    /// Something over the page is closing, and the owner goes on typing here.
    func awaitKeyboard() {
        awaitsKeyboard = true
        takeAwaitedKeyboard()
    }

    /// Takes the keyboard once the page around the field has settled: as the
    /// page opens, a field of the page before it, such as a search the owner
    /// typed in, can still be in the window. A field that is off, as while the
    /// service starts, waits until it is on.
    func takeAwaitedKeyboard() {
        Task {
            guard awaitsKeyboard, isEditable, let window else { return }
            awaitsKeyboard = false
            // The composer of a page has the keyboard from the page's opening.
            // The press that opened a box beside it says where the owner types.
            let isOpening = opensBesideTheComposer && !hasOpened
            hasOpened = true
            if isOpening, let composer = window.firstResponder as? PlainTextView,
                !composer.opensBesideTheComposer
            {
                window.makeFirstResponder(self)
                return
            }
            // The owner is typing in another field, such as a chat's new name.
            // A reply's text can have the keyboard too, as AppKit hands it on
            // when a menu that had it closes, but nobody types there.
            if let other = window.firstResponder as? NSTextView, other.isEditable { return }
            window.makeFirstResponder(self)
        }
    }

    /// No file, picture or text is taken by dropping it here.
    override var acceptableDragTypes: [NSPasteboard.PasteboardType] { [] }

    /// A paste takes only the plain text of what was copied.
    override var readablePasteboardTypes: [NSPasteboard.PasteboardType] { [.string] }

    /// A copied image or file goes beside the draft. Words go into it.
    override func paste(_ sender: Any?) {
        if let filePaste, filePaste.holdsFile(copied) {
            filePaste.take(copied)
        } else if let text = copied.string(forType: .string), textPaste?.take(text) == true {
            // It stands beside the draft now, and not in it.
        } else {
            super.paste(sender)
        }
    }

    /// "Paste" can be picked for a copied file too, which AppKit would
    /// leave grey, as the field reads only text.
    override func validateUserInterfaceItem(_ item: any NSValidatedUserInterfaceItem) -> Bool {
        if item.action == #selector(paste(_:)), isEditable, let filePaste,
            filePaste.holdsFile(copied)
        {
            return true
        }
        return super.validateUserInterfaceItem(item)
    }

    /// Return sends. Shift-Return makes a new line, as in most chat apps on
    /// the Mac; Option-Return already does, by its own command.
    override func insertNewline(_ sender: Any?) {
        if Self.returnMakesALine(heldKeys()) {
            insertNewlineIgnoringFieldEditor(sender)
        } else {
            onReturn()
        }
    }

    /// Whether Return with these keys held makes a new line, not a send.
    static func returnMakesALine(_ keys: NSEvent.ModifierFlags) -> Bool {
        keys.contains(.shift) || keys.contains(.option)
    }

    /// Turns off every change the Mac would make to what is typed, and sets
    /// the canvas's look.
    func setUpAsComposerField(style: TextStyle) {
        isRichText = false
        importsGraphics = false
        allowsUndo = true
        isAutomaticQuoteSubstitutionEnabled = false
        isAutomaticDashSubstitutionEnabled = false
        isAutomaticTextReplacementEnabled = false
        isAutomaticSpellingCorrectionEnabled = false
        isContinuousSpellCheckingEnabled = false
        isGrammarCheckingEnabled = false
        isAutomaticLinkDetectionEnabled = false
        isAutomaticDataDetectionEnabled = false
        smartInsertDeleteEnabled = false
        writingToolsBehavior = .none
        drawsBackground = false
        textContainerInset = .zero
        textContainer?.lineFragmentPadding = 0
        textContainer?.widthTracksTextView = true
        isHorizontallyResizable = false
        isVerticallyResizable = true
        autoresizingMask = [.width]
        minSize = .zero
        maxSize = CGSize(width: CGFloat.greatestFiniteMagnitude, height: .greatestFiniteMagnitude)
        let font = style.appKitFont()
        let lines = NSMutableParagraphStyle()
        lines.minimumLineHeight = style.lineHeight
        lines.maximumLineHeight = style.lineHeight
        self.font = font
        defaultParagraphStyle = lines
        typingAttributes = [.font: font, .paragraphStyle: lines]
        layoutManager?.delegate = centredLines
    }

    /// How many characters stand after the cursor, or after what is selected.
    var afterCursor: Int {
        (string as NSString).substring(from: NSMaxRange(selectedRange())).count
    }

    /// Puts the cursor where so many characters stand after it.
    func putCursor(leaving after: Int) {
        // A character can be of several units of the text view's.
        let place = String(string.dropLast(after)).utf16.count
        setSelectedRange(NSRange(location: place, length: 0))
        scrollRangeToVisible(selectedRange())
    }

    /// Draws `count` characters marked, those before the last `after` ones.
    /// The mark is no part of the words: it lies on the layout alone, so what
    /// is sent stays plain.
    func marks(_ count: Int, leaving after: Int) {
        guard let layoutManager else { return }
        let words = string as NSString
        let everything = NSRange(location: 0, length: words.length)
        for key in [NSAttributedString.Key.backgroundColor, .foregroundColor] {
            layoutManager.removeTemporaryAttribute(key, forCharacterRange: everything)
        }
        let before = string.dropLast(after)
        let length = String(before.suffix(count)).utf16.count
        guard length > 0 else { return }
        layoutManager.addTemporaryAttributes(
            [
                .backgroundColor: Palette.forAppKit(Palette.lampHalo),
                .foregroundColor: Palette.forAppKit(Palette.teal),
            ],
            forCharacterRange: NSRange(
                location: String(before).utf16.count - length, length: length))
    }

    /// Draws these words marked too. Their colour stays, since they are the
    /// owner's own and only new.
    func marksAdded(_ ranges: [Range<Int>]) {
        let end = (string as NSString).length
        for range in ranges where range.upperBound <= end {
            layoutManager?.addTemporaryAttribute(
                .backgroundColor, value: Palette.forAppKit(Palette.lampHalo),
                forCharacterRange: NSRange(range))
        }
    }

    /// How many lines the words take at a width, measured on the words
    /// with the field's own font and line height.
    func lineCount(within width: CGFloat) -> Int {
        let words = NSAttributedString(
            string: string.isEmpty ? " " : string, attributes: typingAttributes)
        let height = words.boundingRect(
            with: CGSize(width: width, height: .greatestFiniteMagnitude),
            options: [.usesLineFragmentOrigin, .usesFontLeading]
        ).height
        return Int((height / ComposerField.style.lineHeight).rounded(.up))
    }

    /// Tab leaves the composer for the next control, as it leaves any
    /// field. Option-Tab, which AppKit sends as its own command, still types
    /// a tab.
    override func insertTab(_ sender: Any?) {
        window?.selectNextKeyView(self)
    }

    /// Shift-Tab leaves the composer for the control before it.
    override func insertBacktab(_ sender: Any?) {
        window?.selectPreviousKeyView(self)
    }
}
