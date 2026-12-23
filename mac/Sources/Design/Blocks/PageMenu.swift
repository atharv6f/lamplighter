// A menu drawn inside the window, such as a chat's own menu or the list of
// permission modes. It is a block, not the Mac's own menu, because a view
// with no window cannot draw a native menu, so a native one could not be in
// the gallery. The screen places it over the page and says what closing it
// does. Escape closes it, and so does a click anywhere outside it, as a Mac
// menu closes; the arrow keys move between its entries.

import AppKit
import SwiftUI
import Words

/// How wide a menu in the window is.
public enum PageMenuWidth: Sendable {
    /// A chat's or a folder's own menu.
    case regular
    /// A menu whose entries carry a line under their words, such as the
    /// permission modes.
    case wide
}

/// A menu drawn in the window: its entries in a raised card.
public struct PageMenu<Entries: View>: View {
    let width: PageMenuWidth
    let field: FocusState<Bool>.Binding?
    let close: () -> Void
    let entries: Entries
    @FocusState private var focused: Bool

    /// The menu, its width, the field in it that is typed in first, if it has
    /// one, what closing it does, and its entries.
    public init(
        width: PageMenuWidth = .regular, field: FocusState<Bool>.Binding? = nil,
        close: @escaping () -> Void,
        @ViewBuilder entries: () -> Entries
    ) {
        self.width = width
        self.field = field
        self.close = close
        self.entries = entries()
    }

    /// The card, raised above the page by the menu's shadow. It takes the
    /// keyboard when it opens, or its field does, so the arrow keys reach it.
    public var body: some View {
        let shape = RoundedRectangle(cornerRadius: Radius.card)
        return VStack(alignment: .leading, spacing: Space.inControl) { entries }
            .padding(Space.related)
            .frame(width: width == .regular ? 264 : 400, alignment: .leading)
            .background(shape.fill(Palette.bg).dropShadow(.menu))
            .overlay(shape.strokeBorder(Palette.line))
            .focusable()
            .focusEffectDisabled()
            .focused($focused)
            .onAppear(perform: takeFocus)
            .onExitCommand(perform: close)
            .onMoveCommand(perform: moveBetweenEntries)
            .background(MenuWatch(close: close))
    }

    /// Only one of the two asks: with both, the menu wins and its field gets
    /// none of the letters.
    private func takeFocus() {
        if let field { field.wrappedValue = true } else { focused = true }
    }

    /// Up and down move the keyboard's focus to the entry before or after,
    /// as Shift-Tab and Tab do.
    private func moveBetweenEntries(_ direction: MoveCommandDirection) {
        let window = NSApp.keyWindow
        switch direction {
        case .down: window?.selectNextKeyView(nil)
        case .up: window?.selectPreviousKeyView(nil)
        default: break
        }
    }
}

/// Closes a menu when a click lands in its window outside it, or on Escape.
/// As with a Mac menu, that click only closes it: it does not also press what
/// it landed on, so a click on the control that opened the menu does not open
/// it again.
private struct MenuWatch: NSViewRepresentable {
    let close: () -> Void

    func makeNSView(context: Context) -> MenuWatchView {
        let view = MenuWatchView()
        view.close = close
        return view
    }

    func updateNSView(_ view: MenuWatchView, context: Context) {
        view.close = close
    }

    static func dismantleNSView(_ view: MenuWatchView, coordinator: ()) {
        view.stopWatching()
    }
}

/// The view behind a menu that watches the window's clicks and Escape while
/// the menu is in it. It also takes the keyboard from the composer's field for
/// that time: SwiftUI's own focus does not move it off that AppKit view, so
/// what was typed for the menu went into the message.
final class MenuWatchView: NSView {
    var close: () -> Void = {}
    private var watcher: Any?
    /// The composer's field that had the keyboard when the menu opened.
    private weak var composer: PlainTextView?

    override func viewWillMove(toWindow newWindow: NSWindow?) {
        if newWindow == nil { giveKeyboardBack() }
        super.viewWillMove(toWindow: newWindow)
    }

    override func viewDidMoveToWindow() {
        super.viewDidMoveToWindow()
        stopWatching()
        guard window != nil else { return }
        takeKeyboard()
        watcher = NSEvent.addLocalMonitorForEvents(
            matching: [.leftMouseDown, .rightMouseDown, .keyDown]
        ) { [weak self] event in
            let key = event.type == .keyDown ? event.keyCode : nil
            let place = event.locationInWindow
            let windowNumber = event.windowNumber
            // AppKit calls a local watcher on the main thread.
            let closes = MainActor.assumeIsolated { () -> Bool in
                guard let self else { return false }
                let closes =
                    if let key {
                        self.isEscape(key, inWindow: windowNumber)
                    } else {
                        self.isOutside(place, inWindow: windowNumber)
                    }
                if closes { self.close() }
                return closes
            }
            return closes ? nil : event
        }
    }

    /// Whether a click at this place of the window numbered so is in this
    /// view's window and outside the menu.
    func isOutside(_ place: NSPoint, inWindow windowNumber: Int) -> Bool {
        guard let window, window.windowNumber == windowNumber else { return false }
        return !bounds.contains(convert(place, from: nil))
    }

    /// Whether a key pressed in the window numbered so is an Escape for the
    /// menu. While a word is being composed, as in Japanese, it is for that
    /// word.
    func isEscape(_ key: UInt16, inWindow windowNumber: Int) -> Bool {
        guard let window, window.windowNumber == windowNumber else { return false }
        let composing = (window.firstResponder as? NSTextView)?.hasMarkedText() ?? false
        return key == Self.escape && !composing
    }

    private func takeKeyboard() {
        guard let field = window?.firstResponder as? PlainTextView else { return }
        composer = field
        window?.makeFirstResponder(nil)
    }

    /// The owner goes on typing where they were, unless what the menu did
    /// opened a field of its own, such as a chat's new name.
    private func giveKeyboardBack() {
        defer { composer = nil }
        guard let window, let composer, composer.window === window else { return }
        if let field = window.firstResponder as? NSTextView {
            let middle = NSPoint(x: field.bounds.midX, y: field.bounds.midY)
            if isOutside(field.convert(middle, to: nil), inWindow: window.windowNumber) { return }
        }
        window.makeFirstResponder(composer)
    }

    func stopWatching() {
        if let watcher { NSEvent.removeMonitor(watcher) }
        watcher = nil
    }

    /// The number of the Escape key on every Mac keyboard.
    static let escape: UInt16 = 53
}

/// The small heading over a part of a menu.
public struct MenuHeading: View {
    let words: AppWords

    /// The heading.
    public init(_ words: AppWords) {
        self.words = words
    }

    /// The heading, set in as far as the entries' words.
    public var body: some View {
        Phrase(words, .sideHeading)
            .padding(.top, Space.related)
            .padding(.horizontal, Space.blocks)
            .padding(.bottom, Space.inControl)
    }
}

/// What stands at an entry's right.
public enum MenuEntryMark: Sendable {
    /// Nothing.
    case none
    /// A tick: this entry is the one chosen.
    case chosen
    /// A chevron: the entry opens another menu.
    case opens
}

/// One entry of a menu.
public struct MenuEntry: View {
    let words: AppWords
    let icon: Icon?
    let mark: MenuEntryMark
    let action: () -> Void

    /// The entry: its words, perhaps an icon, what stands at its right, and
    /// what pressing it does.
    public init(
        _ words: AppWords, icon: Icon? = nil, mark: MenuEntryMark = .none,
        action: @escaping () -> Void
    ) {
        self.words = words
        self.icon = icon
        self.mark = mark
        self.action = action
    }

    /// The entry, as a plain button.
    public var body: some View {
        Button(action: action) {
            HStack(spacing: icon == nil ? Space.related : Space.blocks) {
                if let icon {
                    IconView(icon, size: .size16).foregroundStyle(Palette.ink3)
                }
                Text(verbatim: words.text)
                    .textStyle(.body)
                    .foregroundStyle(Palette.ink)
                    .frame(maxWidth: .infinity, alignment: .leading)
                switch mark {
                case .none: EmptyView()
                case .chosen: IconView(.check, size: .size14).foregroundStyle(Palette.ink)
                case .opens: IconView(.chev, size: .size13).foregroundStyle(Palette.ink3)
                }
            }
            .padding(.vertical, Space.related)
            .padding(.horizontal, Space.blocks)
            .contentShape(RoundedRectangle(cornerRadius: Radius.small))
        }
        .buttonStyle(.press(.row))
        .accessibilityAddTraits(mark == .chosen ? .isSelected : [])
    }
}

/// The way back from a menu opened by another menu's entry.
public struct MenuBack: View {
    let words: AppWords
    let action: () -> Void

    /// The way back: the opened menu's own name, and what pressing it does.
    public init(_ words: AppWords, action: @escaping () -> Void) {
        self.words = words
        self.action = action
    }

    /// A back mark and the words, quiet and small.
    public var body: some View {
        Button(action: action) {
            HStack(spacing: Space.related) {
                IconView(.back, size: .size13)
                Text(verbatim: words.text).textStyle(.small.semibold)
            }
            .foregroundStyle(Palette.ink3)
            .padding(.top, Space.related)
            .padding(.leading, Space.related)
            .padding(.trailing, Space.blocks)
            .padding(.bottom, Space.inControl)
            .contentShape(Rectangle())
        }
        .buttonStyle(.press(.link))
    }
}

/// The line between two parts of a menu.
public struct MenuRule: View {
    /// The line.
    public init() {}

    /// A hairline, set in a little from the card's sides.
    public var body: some View {
        Rectangle()
            .fill(Palette.line)
            .frame(height: 1)
            .padding(.vertical, Space.related)
            .padding(.horizontal, Space.inControl)
            .accessibilityHidden(true)
    }
}
