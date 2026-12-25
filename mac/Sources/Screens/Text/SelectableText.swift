// The one text view that can be selected, which the two views of text the
// app did not write use for a message's words. It is AppKit's, because only
// AppKit lets the app say what selecting may lead to: its menu holds "Copy"
// and nothing else, a copy goes to this Mac's clipboard only and gives the
// text as shown, nothing can be dragged out, and neither the writing tools nor
// the look-up of a word nor the Services menu can take the text. Any of those
// could hand a chat's words to a system service at one gesture.

import AppKit
import Core
import Design
import SwiftUI

/// Pieces of a text as the selectable view draws them, with the copy of any
/// part of it.
struct ShownText: Equatable {
    /// The text as drawn: each unseen character's name in its mark.
    let drawn: NSAttributedString

    /// The pieces in a role. An unseen piece is drawn as its name in the
    /// mark, and a host's characters outside plain ASCII as themselves in the
    /// mark.
    init(_ pieces: [TextPiece], role: TextRole) {
        let drawn = NSMutableAttributedString()
        for piece in pieces {
            switch piece {
            case .shown(let characters):
                drawn.append(
                    NSAttributedString(string: characters, attributes: role.appKitAttributes))
            case .unseen(let name):
                var attributes = TextMark.appKitAttributes
                attributes[.copiedAs] = CopiedAs("[\(name)]")
                // Thin spaces inside the mark stand in for the box's padding.
                drawn.append(
                    NSAttributedString(string: "\u{2009}\(name)\u{2009}", attributes: attributes))
            case .outsideASCII(let characters):
                drawn.append(
                    NSAttributedString(string: characters, attributes: TextMark.appKitAttributes))
            }
        }
        self.drawn = drawn
    }

    static func == (left: ShownText, right: ShownText) -> Bool {
        sameText(left.drawn, right.drawn)
    }

    /// Whether two drawn texts draw and copy alike. Their marks are never
    /// equal, so each stays its own run of attributes, and AppKit's own test
    /// of equal texts would find a text rebuilt from the same pieces
    /// different. So the runs are compared, each mark by what it copies as.
    static func sameText(_ left: NSAttributedString, _ right: NSAttributedString) -> Bool {
        left.string == right.string && runs(of: left) == runs(of: right)
    }

    private static func runs(of text: NSAttributedString) -> [NSDictionary] {
        var runs: [NSDictionary] = []
        text.enumerateAttributes(in: NSRange(location: 0, length: text.length)) {
            attributes, range, _ in
            var compared = attributes
            if let mark = attributes[.copiedAs] as? CopiedAs {
                compared[.copiedAs] = mark.text
            }
            compared[runStart] = range.location
            runs.append(compared as NSDictionary)
        }
        return runs
    }

    /// Where a run starts, compared with its attributes.
    private static let runStart = NSAttributedString.Key("runStart")

    /// The copy of a part of the drawn text: its characters as drawn, and each
    /// unseen character spelled out as its name in brackets, whole even when
    /// the selection takes only part of its mark. Any other characters drawn
    /// for what they stand for, such as a reply's rule, copy as that.
    static func copy(of part: NSAttributedString) -> String {
        var copy = ""
        let whole = NSRange(location: 0, length: part.length)
        part.enumerateAttribute(.copiedAs, in: whole) { value, range, _ in
            if let standsFor = value as? CopiedAs {
                copy += standsFor.text
            } else {
                copy += part.attributedSubstring(from: range).string
            }
        }
        return copy
    }
}

/// What some drawn characters give in a copy, such as an unseen character's
/// name in brackets for the characters of its mark. Each piece has its own,
/// so two marks side by side with the same name stay two marks: a run of
/// attributes ends where the value changes, and two of these are never equal.
final class CopiedAs: NSObject {
    let text: String

    init(_ text: String) {
        self.text = text
    }
}

extension NSAttributedString.Key {
    /// Marks characters that a copy gives as something else.
    static let copiedAs = NSAttributedString.Key("copiedAs")
}

/// A text the owner can select and copy, as tall as its lines at the width it
/// is given.
struct SelectableText: NSViewRepresentable {
    let shown: ShownText

    func makeNSView(context: Context) -> SelectableTextView {
        // TextKit 1, whose layout says where each line and character is, for
        // what a reply draws behind its words.
        let view = SelectableTextView(usingTextLayoutManager: false)
        view.setUpAsSelectableText()
        return view
    }

    func updateNSView(_ view: SelectableTextView, context: Context) {
        let ground = context.environment.ground
        view.webPageOpener = context.environment.webPageOpener
        view.linkTextAttributes = LinkLook.appKitAttributes(on: ground)
        hold(in: view, atScale: context.environment.textScale)
    }

    func sizeThatFits(
        _ proposal: ProposedViewSize, nsView view: SelectableTextView, context: Context
    ) -> CGSize? {
        // SwiftUI can ask for a size before it hands the view a new text
        // size, as after View > Bigger. Measured on the text the view still
        // held, the words got the room of their old size and wrapped out of
        // it, so the view takes the text at the new size first.
        let scale = context.environment.textScale
        if view.heldScale != scale { hold(in: view, atScale: scale) }
        let width = proposal.width.flatMap { $0.isFinite ? $0 : nil } ?? .greatestFiniteMagnitude
        return view.size(within: width)
    }

    /// Gives the view the text at a text size, unless it holds it already:
    /// setting the same text again would drop the owner's selection.
    private func hold(in view: SelectableTextView, atScale scale: CGFloat) {
        view.heldScale = scale
        let drawn = shown.drawn.atTextScale(scale)
        guard let storage = view.textStorage, !ShownText.sameText(storage, drawn) else { return }
        storage.setAttributedString(drawn)
    }
}

/// Where a copy is written, so a test can see what was written and how.
@MainActor protocol CopyBoard: AnyObject {
    @discardableResult func prepareForNewContents(with options: NSPasteboard.ContentsOptions)
        -> Int
    @discardableResult func setString(
        _ string: String, forType dataType: NSPasteboard.PasteboardType
    ) -> Bool
}

extension NSPasteboard: CopyBoard {}

/// Writes a copy to the clipboard for this Mac only, so it does not travel to
/// the owner's other devices. Says whether the clipboard took it.
@discardableResult
@MainActor func copyForThisMacOnly(_ text: String, to board: any CopyBoard) -> Bool {
    board.prepareForNewContents(with: .currentHostOnly)
    return board.setString(text, forType: .string)
}

/// AppKit's text view, read-only, with selecting led only to "Copy".
final class SelectableTextView: NSTextView {
    /// Where "Copy" writes. Only a test sets another.
    var board: any CopyBoard = NSPasteboard.general

    /// What opens a reply's link, or nil where nothing may.
    var webPageOpener: WebPageOpener?

    /// The text size the view's text was last drawn at.
    var heldScale: CGFloat?

    /// Centres the words in their lines.
    private let centredLines = CentredLines()

    /// The words can be selected with the pointer, but they are no stop for
    /// Tab: a stop must show where the keyboard is, and a text view that
    /// cannot be typed in draws no focus ring.
    override var canBecomeKeyView: Bool { false }

    /// VoiceOver's list of the headings in the text.
    private lazy var headingRotor = HeadingRotor(view: self)

    /// The sizes measured for the text as it is, by width. SwiftUI asks
    /// again at the same widths on every layout pass, and each measure lays
    /// the whole text out on a copy, which a chat of thousands of rows
    /// cannot afford at every frame. Any edit of the text forgets them.
    fileprivate var measured: [CGFloat: CGSize] = [:]

    /// What the text marks to draw behind its words, then the words.
    override func draw(_ dirtyRect: NSRect) {
        drawBehindWords()
        super.draw(dirtyRect)
    }

    /// The headings in the text, for VoiceOver to move between, when it has
    /// any.
    override func accessibilityCustomRotors() -> [NSAccessibilityCustomRotor] {
        let own = super.accessibilityCustomRotors()
        guard !headingRanges.isEmpty else { return own }
        return own + [
            NSAccessibilityCustomRotor(rotorType: .heading, itemSearchDelegate: headingRotor)
        ]
    }

    /// Sets the view up to be read and selected and nothing more.
    func setUpAsSelectableText() {
        isEditable = false
        isSelectable = true
        isRichText = true
        importsGraphics = false
        isAutomaticLinkDetectionEnabled = false
        isAutomaticDataDetectionEnabled = false
        writingToolsBehavior = .none
        usesFindBar = false
        drawsBackground = false
        textContainerInset = .zero
        textContainer?.lineFragmentPadding = 0
        textContainer?.widthTracksTextView = true
        isHorizontallyResizable = false
        isVerticallyResizable = false
        textStorage?.delegate = self
        layoutManager?.delegate = centredLines
    }

    /// VoiceOver reads the words as text, not as a box to type in: they
    /// cannot be changed.
    override func accessibilityRole() -> NSAccessibility.Role? {
        .staticText
    }

    /// The menu of a secondary click: "Copy", and nothing else.
    override func menu(for event: NSEvent) -> NSMenu? {
        let copying = NSMenuItem(
            title: TextWords.copy.text, action: #selector(copy(_:)), keyEquivalent: "")
        // To this view, whichever view has the keyboard's focus.
        copying.target = self
        let menu = NSMenu()
        menu.addItem(copying)
        return menu
    }

    /// Writes the selected part, as shown, to this Mac's clipboard.
    override func copy(_ sender: Any?) {
        let selected = selectedRange()
        guard selected.length > 0, let storage = textStorage else { return }
        copyForThisMacOnly(
            ShownText.copy(of: storage.attributedSubstring(from: selected)), to: board)
    }

    /// Nothing is handed to the Services menu.
    override func validRequestor(
        forSendType sendType: NSPasteboard.PasteboardType?,
        returnType: NSPasteboard.PasteboardType?
    ) -> Any? {
        nil
    }

    /// No other way writes the selection anywhere: not a drag, not a service.
    override func writeSelection(
        to pboard: NSPasteboard, types: [NSPasteboard.PasteboardType]
    ) -> Bool {
        false
    }

    /// Nothing can be dragged out of the window.
    override func dragSelection(with event: NSEvent, offset mouseOffset: NSSize, slideBack: Bool)
        -> Bool
    {
        false
    }

    /// A force click, or a tap with three fingers, looks up nothing.
    override func quickLook(with event: NSEvent) {}

    /// A reply's link shows its card; nothing else in a text is a link.
    override func clicked(onLink link: Any, at charIndex: Int) {
        guard let link = link as? ReplyLink else { return }
        showCard(of: link, at: charIndex)
    }

    /// One message's text is selected at a time: leaving this one lets go of
    /// its selection.
    override func resignFirstResponder() -> Bool {
        let leaving = super.resignFirstResponder()
        if leaving {
            setSelectedRange(NSRange(location: 0, length: 0))
        }
        return leaving
    }

    /// The size the text takes at a width: as tall as its lines, and no wider
    /// than its longest line. It is measured on a copy of the text, so the
    /// view's own lines stay set at the width of its frame: SwiftUI asks for
    /// sizes at widths it then does not give, and a view left wrapped at one
    /// of those drew its lines narrower and taller than its frame, over the
    /// parts under it.
    func size(within width: CGFloat) -> CGSize {
        if let known = measured[width] { return known }
        guard let storage = textStorage else { return .zero }
        let container = NSTextContainer(
            size: CGSize(width: width, height: .greatestFiniteMagnitude))
        container.lineFragmentPadding = textContainer?.lineFragmentPadding ?? 0
        let layout = NSLayoutManager()
        layout.addTextContainer(container)
        let copy = NSTextStorage(attributedString: storage)
        copy.addLayoutManager(layout)
        layout.ensureLayout(for: container)
        let used = layout.usedRect(for: container)
        // A rule's line runs across the whole width, so a text holding one
        // takes all of it rather than its longest line's.
        let wide = width < .greatestFiniteMagnitude && copy.holdsARule
        let size = CGSize(
            width: wide ? width : min(width, ceil(used.width)), height: ceil(used.height))
        measured[width] = size
        return size
    }
}

extension SelectableTextView: NSTextStorageDelegate {
    /// The text changed, so every size measured for it is out of date.
    nonisolated func textStorage(
        _ textStorage: NSTextStorage, didProcessEditing editedMask: NSTextStorageEditActions,
        range editedRange: NSRange, changeInLength delta: Int
    ) {
        MainActor.assumeIsolated { measured = [:] }
    }
}
