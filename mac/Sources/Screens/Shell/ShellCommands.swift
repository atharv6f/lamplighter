// The app's own items in the Mac's menus, with their usual keys: Settings in
// the app's menu (Command-comma), New Chat in the File menu (Command-N), Find
// in the Edit menu (Command-F), which opens Search, the ways to Search, to what
// needs the owner and to Jobs in the Go menu, and the text's size in the View
// menu (Command-plus, Command-minus, Command-0), with Command-= for
// Bigger as well. Each that opens a page brings the window forward first, so it
// works with the window closed.

import Core
import Design
import SwiftUI
import Words

/// The app's items in the Mac's menus.
public struct ShellCommands: Commands {
    let navigation: @MainActor () -> Navigation
    let needsYouFirst: @MainActor () -> Route?
    let bringForward: @MainActor () -> Void
    @Binding var textScale: Double

    /// The items, opening pages in the shell the window shows, bringing the
    /// window forward, and setting the text's size. `needsYouFirst` is the
    /// page of the first thing that needs the owner, if anything does.
    public init(
        navigation: @escaping @MainActor () -> Navigation,
        needsYouFirst: @escaping @MainActor () -> Route?,
        bringForward: @escaping @MainActor () -> Void, textScale: Binding<Double>
    ) {
        self.navigation = navigation
        self.needsYouFirst = needsYouFirst
        self.bringForward = bringForward
        _textScale = textScale
    }

    /// The items, each in its usual menu.
    public var body: some Commands {
        CommandGroup(replacing: .appSettings) {
            item(ShellCommandWords.settings, key: ",") { open(.settings(.general)) }
        }
        CommandGroup(replacing: .newItem) {
            item(ShellCommandWords.newChat, key: "n") { open(.home) }
        }
        CommandGroup(after: .textEditing) {
            item(ShellCommandWords.find, key: "f") { open(.search) }
        }
        CommandMenu(ShellCommandWords.go.text) {
            item(ShellCommandWords.search, key: "k") { open(.search) }
            item(ShellCommandWords.needsYou, key: "1") { openWhatNeedsYou() }
            item(ShellCommandWords.jobs, key: "2") { open(.jobs) }
        }
        CommandGroup(before: .toolbar) {
            item(ShellCommandWords.bigger, key: "+") {
                textScale = Double(TextScale.bigger(than: CGFloat(textScale)))
            }
            item(ShellCommandWords.smaller, key: "-") {
                textScale = Double(TextScale.smaller(than: CGFloat(textScale)))
            }
            item(ShellCommandWords.actualSize, key: "0") { textScale = 1 }
            Divider()
        }
    }

    private func item(
        _ words: AppWords, key: KeyEquivalent, action: @escaping @MainActor () -> Void
    ) -> some View {
        Button(words.text, action: action).keyboardShortcut(key, modifiers: .command)
    }

    /// Brings the window forward, and shows what needs the owner first, with
    /// the rest listed beside it. With nothing to show, the window stays as it
    /// is.
    func openWhatNeedsYou() {
        guard let page = needsYouFirst() else { return bringForward() }
        open(page)
        ChatsInOrderWindow.of(navigation(), local: [:]).list = .needsYou
    }

    /// Brings the window forward, then shows the page as the side menu
    /// would.
    func open(_ route: Route) {
        bringForward()
        navigation().openTop(route)
    }
}

/// The words of the app's menu items.
enum ShellCommandWords {
    static let settings: AppWords = "Settings…"
    static let newChat: AppWords = "New Chat"
    static let find: AppWords = "Find…"
    static let go: AppWords = "Go"
    static let search: AppWords = "Search"
    static let needsYou: AppWords = "The First Thing That Needs You"
    static let jobs: AppWords = "Jobs"
    static let bigger: AppWords = "Bigger"
    static let smaller: AppWords = "Smaller"
    static let actualSize: AppWords = "Actual Size"
}

extension View {
    /// Makes Command-= a key for Bigger too. The View menu's Bigger is
    /// Command-plus, which takes Shift on most keyboards; the Mac's own apps
    /// take the same key without it. The button behind the window's page
    /// is there only for its key: it is never seen, clicked, focused or read.
    public func biggerOnCommandEquals(_ textScale: Binding<Double>) -> some View {
        background {
            Button(ShellCommandWords.bigger.text) {
                textScale.wrappedValue = Double(
                    TextScale.bigger(than: CGFloat(textScale.wrappedValue)))
            }
            .keyboardShortcut("=", modifiers: .command)
            .focusable(false)
            .opacity(0)
            .frame(width: 0, height: 0)
            .allowsHitTesting(false)
            .accessibilityHidden(true)
        }
    }

    /// Draws this view's text at the owner's text size, a share of the
    /// canvas's sizes, kept within the View menu's smallest and largest.
    public func drawsText(atScale scale: Double) -> some View {
        environment(\.textScale, TextScale.within(CGFloat(scale)))
    }
}
