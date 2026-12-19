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
                attributes[.unseenName] = UnseenName(name)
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

    private init(drawn: NSAttributedString) {
        self.drawn = drawn
    }

    /// The text as code in a role of the mono typeface: each line's wrapped
    /// rows start past its own indentation (`codeWrapColumn`), so a long line
    /// keeps the level it is read at.
    func wrappedAsCode(role: TextRole) -> ShownText {
        let column = NSAttributedString(string: "0", attributes: role.appKitAttributes).size().width
        let text = NSMutableAttributedString(attributedString: drawn)
        let string = text.string as NSString
        string.enumerateSubstrings(
            in: NSRange(location: 0, length: string.length),
            options: [.byParagraphs, .substringNotRequired]
        ) { _, range, _, _ in
            guard range.length > 0 else { return }
            let style =
                (text.attribute(.paragraphStyle, at: range.location, effectiveRange: nil)
                as? NSParagraphStyle)?.mutableCopy() as? NSMutableParagraphStyle
                ?? NSMutableParagraphStyle()
            let line = Substring(string.substring(with: range))
            style.headIndent = CGFloat(codeWrapColumn(line)) * column
            text.addAttribute(.paragraphStyle, value: style, range: range)
        }
        return Self(drawn: text)
    }

    static func == (left: ShownText, right: ShownText) -> Bool {
        left.drawn.isEqual(to: right.drawn)
    }

    /// The copy of a part of the drawn text: its characters as drawn, and each
    /// unseen character spelled out as its name in brackets, whole even when
    /// the selection takes only part of its mark.
    static func copy(of part: NSAttributedString) -> String {
        var copy = ""
        let whole = NSRange(location: 0, length: part.length)
        part.enumerateAttribute(.unseenName, in: whole) { value, range, _ in
            if let unseen = value as? UnseenName {
                copy += "[\(unseen.name)]"
            } else {
                copy += part.attributedSubstring(from: range).string
            }
        }
        return copy
    }
}

/// The name of one unseen character in the drawn text. Each piece has its own,
/// so two marks side by side with the same name stay two marks: a run of
/// attributes ends where the value changes, and two of these are never equal.
private final class UnseenName: NSObject {
    let name: String

    init(_ name: String) {
        self.name = name
    }
}

extension NSAttributedString.Key {
    /// Marks the characters that draw an unseen character's name.
    fileprivate static let unseenName = NSAttributedString.Key("unseenName")
}

/// A text the owner can select and copy, as tall as its lines at the width it
/// is given.
struct SelectableText: NSViewRepresentable {
    let shown: ShownText

    func makeNSView(context: Context) -> SelectableTextView {
        let view = SelectableTextView(frame: .zero)
        view.setUpAsSelectableText()
        return view
    }

    func updateNSView(_ view: SelectableTextView, context: Context) {
        let drawn = shown.drawn.atTextScale(context.environment.textScale)
        // Setting the same text again would drop the owner's selection.
        guard let storage = view.textStorage, !storage.isEqual(to: drawn) else { return }
        storage.setAttributedString(drawn)
    }

    func sizeThatFits(
        _ proposal: ProposedViewSize, nsView view: SelectableTextView, context: Context
    ) -> CGSize? {
        let width = proposal.width.flatMap { $0.isFinite ? $0 : nil } ?? .greatestFiniteMagnitude
        return view.size(within: width)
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

    /// The text holds no link, and a press on one would open nothing anyway.
    override func clicked(onLink link: Any, at charIndex: Int) {}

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
    /// than its longest line.
    func size(within width: CGFloat) -> CGSize {
        textContainer?.size = CGSize(width: width, height: .greatestFiniteMagnitude)
        let used: CGRect
        if let layout = textLayoutManager {
            layout.ensureLayout(for: layout.documentRange)
            used = layout.usageBoundsForTextContainer
        } else if let layout = layoutManager, let container = textContainer {
            layout.ensureLayout(for: container)
            used = layout.usedRect(for: container)
        } else {
            used = .zero
        }
        return CGSize(width: min(width, ceil(used.width)), height: ceil(used.height))
    }
}
