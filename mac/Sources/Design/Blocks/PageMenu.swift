// A menu drawn inside the window, such as a chat's own menu or the list of
// permission modes. It is a block, not the Mac's own menu, because a view
// with no window cannot draw a native menu, so a native one could not be in
// the gallery. The screen places it over the page and says what closing it
// does. Escape closes it, and so does a click anywhere outside it, as a Mac
// menu closes; Down and Up move a highlight between its entries, and Return
// presses the highlighted one (`menuChoice`).

import AppKit
import SwiftUI
import Words

/// How wide a menu in the window is.
public enum PageMenuWidth: Sendable {
    /// A chat's or a folder's own menu.
    case regular
    /// A menu that holds a row of choices, as the one beside the send button.
    case medium
    /// A menu whose entries carry a line under their words, such as the
    /// permission modes.
    case wide
    /// As wide as what is in it, such as a calendar.
    case fitted

    fileprivate var points: CGFloat? {
        switch self {
        case .regular: 264
        case .medium: 304
        case .wide: 400
        case .fitted: nil
        }
    }
}

/// A menu drawn in the window: its entries in a raised card.
public struct PageMenu<Entries: View>: View {
    let width: PageMenuWidth
    let close: () -> Void
    let entries: Entries
    @FocusState private var focused: Bool
    /// The place of the entry highlighted by Down and Up, if any.
    @State private var highlighted: Int?

    /// The menu, its width, what closing it does, and its entries.
    public init(
        width: PageMenuWidth = .regular, close: @escaping () -> Void,
        @ViewBuilder entries: () -> Entries
    ) {
        self.width = width
        self.close = close
        self.entries = entries()
    }

    /// The card, raised above the page by the menu's shadow. It takes the
    /// keyboard when it opens, so the keys reach it rather than the message
    /// box.
    public var body: some View {
        let shape = RoundedRectangle(cornerRadius: Radius.card)
        return VStack(alignment: .leading, spacing: Space.inControl) { entries }
            .overlayPreferenceValue(MenuChoicesKey.self) { choices in
                GeometryReader { menu in
                    if let highlighted, highlighted < choices.count {
                        let place = menu[choices[highlighted].bounds]
                        RoundedRectangle(cornerRadius: Radius.small)
                            .fill(Palette.ink.opacity(PressShade.held))
                            .frame(width: place.width, height: place.height)
                            .offset(x: place.minX, y: place.minY)
                            .allowsHitTesting(false)
                    }
                }
            }
            .padding(Space.related)
            .frame(width: width.points, alignment: .leading)
            .background(shape.fill(Palette.sheet).dropShadow(.menu))
            .overlay(shape.strokeBorder(Palette.line))
            .liesOverThePage()
            .focusable()
            .focusEffectDisabled()
            .focused($focused)
            .onAppear { focused = true }
            .onExitCommand(perform: close)
            .takesTheKeyboardFromTheComposer()
            .backgroundPreferenceValue(MenuChoicesKey.self) { choices in
                MenuWatch(
                    close: close,
                    move: {
                        highlighted = highlightMoved(highlighted, by: $0, among: choices.count)
                    },
                    press: pressHighlighted(among: choices))
            }
    }

    /// Presses the highlighted entry, or nil while none is. The press may
    /// put other entries in the menu, as "Move to folder" does, so nothing
    /// is highlighted after it.
    private func pressHighlighted(among choices: [MenuChoiceSpot]) -> (() -> Void)? {
        guard let highlighted, highlighted < choices.count else { return nil }
        let press = choices[highlighted].press
        return {
            self.highlighted = nil
            press()
        }
    }
}

extension View {
    /// The keys of a list that is open while the owner types on, such as the
    /// one an "@" opens over the message box. Escape, or a click outside,
    /// closes it. Down and Up move its highlight. Return presses the
    /// highlighted row, and so do Tab, and Right after the last letter in the
    /// box. With `press` nil, those keys do what they do in the box.
    public func takesListKeys(
        close: @escaping () -> Void, move: @escaping (Int) -> Void, press: (() -> Void)?
    ) -> some View {
        background(MenuWatch(close: close, move: move, press: press, take: press))
    }
}

/// Closes a menu when a click lands in its window outside it, or on Escape.
/// As with a Mac menu, that click only closes it: it does not also press what
/// it landed on, so a click on the control that opened the menu does not open
/// it again. Down and Up move the highlight, and Return presses the entry
/// highlighted, while one is. With `take`, Tab and Right take that entry too,
/// as they finish a word in other apps.
private struct MenuWatch: NSViewRepresentable {
    let close: () -> Void
    let move: (Int) -> Void
    let press: (() -> Void)?
    var take: (() -> Void)?

    func makeNSView(context: Context) -> MenuWatchView {
        let view = MenuWatchView()
        updateNSView(view, context: context)
        return view
    }

    func updateNSView(_ view: MenuWatchView, context: Context) {
        view.close = close
        view.move = move
        view.press = press
        view.take = take
    }

    static func dismantleNSView(_ view: MenuWatchView, coordinator: ()) {
        view.stopWatching()
    }
}

/// The view behind a menu that watches the window's clicks and Escape while
/// the menu is in it.
final class MenuWatchView: NSView {
    var close: () -> Void = {}
    var move: (Int) -> Void = { _ in }
    var press: (() -> Void)?
    var take: (() -> Void)?
    private var watcher: Any?

    override func viewDidMoveToWindow() {
        super.viewDidMoveToWindow()
        stopWatching()
        guard window != nil else { return }
        watcher = NSEvent.addLocalMonitorForEvents(
            matching: [.leftMouseDown, .rightMouseDown, .keyDown]
        ) { [weak self] event in
            let key = event.type == .keyDown ? event.keyCode : nil
            let held = event.modifierFlags
            let place = event.locationInWindow
            let windowNumber = event.windowNumber
            // AppKit calls a local watcher on the main thread.
            let taken = MainActor.assumeIsolated { () -> Bool in
                guard let self else { return false }
                if let key {
                    return self.takes(key, with: held, inWindow: windowNumber)
                }
                let closes = self.isOutside(place, inWindow: windowNumber)
                if closes { self.close() }
                return closes
            }
            return taken ? nil : event
        }
    }

    /// Does what a key pressed in the window numbered so does in the menu,
    /// and says whether the menu took it: Escape closes it, Down and Up move
    /// its highlight, and Return presses the highlighted entry. In a list over
    /// the message box Tab and Right take it. A key typed into a field of the
    /// menu, such as a new folder's name, is the field's; the message box under
    /// the menu gets none.
    func takes(
        _ key: UInt16, with held: NSEvent.ModifierFlags = [], inWindow windowNumber: Int
    ) -> Bool {
        if isEscape(key, inWindow: windowNumber) {
            close()
            return true
        }
        guard let window, window.windowNumber == windowNumber, !isTypingInside(window),
            !isComposing(in: window)
        else { return false }
        switch key {
        case Self.down: move(1)
        case Self.up: move(-1)
        case Self.returnKey, Self.enter:
            guard let press else { return false }
            press()
        case Self.tab, Self.right:
            guard let take, isForTheList(key, with: held, in: window) else { return false }
            take()
        default: return false
        }
        return true
    }

    /// Whether a key pressed in the window numbered so is an Escape for the
    /// menu. While a word is being composed, as in Japanese, it is for that
    /// word.
    func isEscape(_ key: UInt16, inWindow windowNumber: Int) -> Bool {
        guard let window, window.windowNumber == windowNumber else { return false }
        return key == Self.escape && !isComposing(in: window)
    }

    /// Whether Tab or Right is meant for the list. Shift-Tab leaves the box, and
    /// Right moves through what is written until it is at the end.
    private func isForTheList(
        _ key: UInt16, with held: NSEvent.ModifierFlags, in window: NSWindow
    ) -> Bool {
        guard held.isDisjoint(with: [.shift, .control, .option, .command]) else { return false }
        return key == Self.tab || cursorIsAtTheEnd(in: window)
    }

    /// Whether the keyboard is in a field that lies in the menu. This view
    /// lies behind the whole card. The message box is never one, also when the
    /// menu lies over it, as the one beside the send button does.
    private func isTypingInside(_ window: NSWindow) -> Bool {
        guard let typing = window.firstResponder as? NSTextView, typing.isEditable,
            !(typing is PlainTextView)
        else { return false }
        return convert(bounds, to: nil).intersects(typing.convert(typing.bounds, to: nil))
    }

    func stopWatching() {
        if let watcher { NSEvent.removeMonitor(watcher) }
        watcher = nil
    }

    /// The numbers of the keys a menu answers, the same on every Mac
    /// keyboard.
    static let escape: UInt16 = 53
    static let down: UInt16 = 125
    static let up: UInt16 = 126
    static let right: UInt16 = 124
    static let tab: UInt16 = 48
    static let returnKey: UInt16 = 36
    /// The Enter key of a keypad.
    static let enter: UInt16 = 76
}

/// Whether a word is being composed, as in Japanese: the keys pick its letters
/// then.
@MainActor private func isComposing(in window: NSWindow) -> Bool {
    (window.firstResponder as? NSTextView)?.hasMarkedText() ?? false
}

/// Whether the cursor of the field that has the keyboard stands after its last
/// letter, where Right has nowhere to go.
@MainActor func cursorIsAtTheEnd(in window: NSWindow) -> Bool {
    guard let typing = window.firstResponder as? NSTextView else { return false }
    let cursor = typing.selectedRange()
    return cursor.length == 0 && cursor.location == (typing.string as NSString).length
}

extension View {
    /// The keys of a search field over a list of its own, such as the models
    /// in a menu. Down and Up move the list's highlight. Return, Tab, and Right
    /// after the last letter pick the highlighted row. With `pick` nil, those
    /// do what they do in the field.
    public func movesThroughItsList(
        move: @escaping (Int) -> Void, pick: (() -> Void)?
    ) -> some View {
        onKeyPress(keys: [.downArrow, .upArrow]) { press in
            guard let window = NSApp.keyWindow, !isComposing(in: window) else { return .ignored }
            move(press.key == .downArrow ? 1 : -1)
            return .handled
        }
        // Return is taken here too: a field nothing was typed in submits nothing.
        .onKeyPress(keys: [.return, .keypadEnter, .tab, .rightArrow], phases: .down) { press in
            guard let pick, let window = NSApp.keyWindow, !isComposing(in: window),
                press.modifiers.isDisjoint(with: [.shift, .control, .option, .command]),
                press.key != .rightArrow || cursorIsAtTheEnd(in: window)
            else { return .ignored }
            pick()
            return .handled
        }
    }
}

extension KeyEquivalent {
    /// The Enter key of a keypad, which sends a character of its own.
    fileprivate static let keypadEnter = KeyEquivalent("\u{3}")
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
    let label: Text
    let detail: AppWords?
    let icon: Icon?
    let mark: MenuEntryMark
    let action: () -> Void

    /// The entry: its words, perhaps an icon, what stands at its right, and
    /// what pressing it does.
    public init(
        _ words: AppWords, icon: Icon? = nil, mark: MenuEntryMark = .none,
        action: @escaping () -> Void
    ) {
        self.init(label: Text(verbatim: words.text), icon: icon, mark: mark, action: action)
    }

    /// The same for an entry named by a record, whose text view drew `label`.
    /// `detail` stands under the name and says what it is.
    public init(
        label: Text, detail: AppWords? = nil, icon: Icon? = nil, mark: MenuEntryMark = .none,
        action: @escaping () -> Void
    ) {
        self.label = label
        self.detail = detail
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
                VStack(alignment: .leading, spacing: 0) {
                    label.textStyle(.body).foregroundStyle(Palette.ink)
                    if let detail {
                        Text(verbatim: detail.text).textStyle(.small)
                            .foregroundStyle(Palette.ink3)
                    }
                }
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
        .menuChoice(action: action)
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
        .menuChoice(action: action)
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
