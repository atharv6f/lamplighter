// The row of an artifact's tabs under its name: a press shows one, a double
// click renames it, a drag moves it, and a menu beside the open one holds
// what else can be done with it.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// How tall the row is, with the line at its foot.
private let rowHeight: CGFloat = 44

/// The row of an artifact's tabs. It isn't there for an artifact with one tab
/// or without any.
struct TabRow: View {
    let tabs: ArtifactTabs
    /// Shows a tab the owner pressed.
    let show: @MainActor (PartId) -> Void
    @State private var widths: [PartId: Double] = [:]
    @State private var drag: TabDrag?
    /// The tab whose menu is open.
    @State private var menu: PartId?

    var body: some View {
        if tabs.tabs.count > 1 {
            row
                .frame(height: rowHeight)
                .frame(maxWidth: .infinity, alignment: .leading)
                .overlay(alignment: .bottom) {
                    Rectangle().fill(Palette.line).frame(height: 1).allowsHitTesting(false)
                }
                .overlayPreferenceValue(OpenTabSpot.self, alignment: .topLeading) { spot in
                    if let menu, let tab = tabs.tabs.first(where: { $0.id == menu }) {
                        // Over the row, since what scrolls cuts off what it holds.
                        GeometryReader { row in
                            menuOf(tab).fixedSize().offset(
                                x: spot.map { max(row[$0].minX, 0) } ?? 0, y: rowHeight - 4)
                        }
                    }
                }
                .accessibilityElement(children: .contain)
                .accessibilityLabel(Text(verbatim: TabWords.tabs.text))
        }
    }

    private var row: some View {
        HStack(spacing: 0) {
            ViewThatFits(in: .horizontal) {
                all
                ScrollViewReader { scroll in
                    ScrollView(.horizontal, showsIndicators: false) { all }
                        .onChange(of: tabs.chosen, initial: true) { _, tab in
                            scroll.scrollTo(tab)
                        }
                }
            }
            if tabs.canChange { AddTabButton(tabs: tabs) }
        }
        .padding(.leading, Space.parts - Space.related)
        .padding(.trailing, Space.cards)
    }

    private var all: some View {
        HStack(spacing: 0) {
            ForEach(Array(tabs.tabs.enumerated()), id: \.element.id) { place, tab in
                one(tab)
                    .onGeometryChange(for: Double.self) {
                        Double($0.size.width)
                    } action: {
                        widths[tab.id] = $0
                    }
                    .offset(x: drag?.shift(of: place) ?? 0)
                    .zIndex(drag?.from == place ? 1 : 0)
                    .id(tab.id)
            }
        }
    }

    @ViewBuilder private func one(_ tab: ArtifactTab) -> some View {
        let isOpen = tab.id == tabs.chosen
        HStack(spacing: 0) {
            if tabs.naming == tab.id {
                TabNameField(tabs: tabs, tab: tab)
            } else if tabs.canChange {
                TabButton(tab: tab, isOpen: isOpen) { show(tab.id) }
                    .simultaneousGesture(
                        TapGesture(count: 2).onEnded { tabs.beginNaming(tab.id) }
                    )
                    .simultaneousGesture(dragging(tab.id))
                    .contextMenu { nativeEntries(tab) }
                    .accessibilityActions { nativeEntries(tab) }
            } else {
                TabButton(tab: tab, isOpen: isOpen) { show(tab.id) }
            }
            if isOpen, tabs.canChange, tabs.naming != tab.id {
                IconButton(.down, TabWords.menu, size: .small) { menu = tab.id }
                    .anchorPreference(key: OpenTabSpot.self, value: .bounds) { $0 }
            }
        }
        .frame(height: rowHeight)
        .overlay(alignment: .bottom) {
            if isOpen { Rectangle().fill(Palette.teal).frame(height: 2) }
        }
    }

    private func dragging(_ tab: PartId) -> some Gesture {
        DragGesture(minimumDistance: 6, coordinateSpace: .global)
            .onChanged { pointer in
                if drag == nil {
                    guard let from = tabs.tabs.firstIndex(where: { $0.id == tab }) else { return }
                    drag = TabDrag(from: from, widths: tabs.tabs.map { widths[$0.id] ?? 0 })
                }
                drag?.moves(by: pointer.translation.width)
            }
            .onEnded { _ in
                guard let place = drag?.place else { return }
                drag?.settles()
                Task {
                    await tabs.move(tab, to: place)
                    drag = nil
                }
            }
    }

    private func menuOf(_ tab: ArtifactTab) -> some View {
        PageMenu(close: { menu = nil }) {
            ForEach(entries(tab), id: \.words.text) { entry in
                MenuEntry(entry.words) {
                    menu = nil
                    entry.action()
                }
            }
        }
    }

    /// The same in the Mac's own menu, on a right click, and as VoiceOver's
    /// actions. There a tab can also be moved, for whoever can't drag it.
    @ViewBuilder private func nativeEntries(_ tab: ArtifactTab) -> some View {
        ForEach(entries(tab) + moves(tab), id: \.words.text) { entry in
            Button(entry.words.text, action: entry.action)
        }
    }

    private struct Entry {
        let words: AppWords
        let action: @MainActor () -> Void
    }

    private func entries(_ tab: ArtifactTab) -> [Entry] {
        [
            Entry(words: ChatsInOrderWords.rename) { tabs.beginNaming(tab.id) },
            Entry(words: TabWords.duplicate) { Task { await tabs.duplicate(tab.id) } },
            Entry(words: DeletingWords.delete) { Task { await tabs.delete(tab.id) } },
        ]
    }

    private func moves(_ tab: ArtifactTab) -> [Entry] {
        guard let at = tabs.tabs.firstIndex(where: { $0.id == tab.id }) else { return [] }
        let left = Entry(words: TabWords.moveLeft) {
            Task { await tabs.move(tab.id, to: at - 1) }
        }
        let right = Entry(words: TabWords.moveRight) {
            Task { await tabs.move(tab.id, to: at + 1) }
        }
        return (at > 0 ? [left] : []) + (at + 1 < tabs.tabs.count ? [right] : [])
    }
}

/// Where the button with the open tab's menu is.
private struct OpenTabSpot: PreferenceKey {
    static let defaultValue: Anchor<CGRect>? = nil

    static func reduce(value: inout Anchor<CGRect>?, nextValue: () -> Anchor<CGRect>?) {
        value = value ?? nextValue()
    }
}

/// One tab: the icon of its kind and its name.
private struct TabButton: View {
    let tab: ArtifactTab
    let isOpen: Bool
    let show: () -> Void

    var body: some View {
        Button(action: show) {
            HStack(spacing: Space.inControl) {
                IconView(TabKinds.icon(tab.type), size: .size15)
                    .foregroundStyle(isOpen ? Palette.teal : Palette.ink3)
                    // A board's icon is wider than its square, and would touch the name.
                    .frame(width: 18)
                RecordTextView(RecordText(tab.name), role: isOpen ? .openTab : .tab)
                    .lineLimit(1)
            }
            .padding(.horizontal, Space.related)
            .frame(maxWidth: 220)
            .fixedSize(horizontal: true, vertical: false)
            .frame(height: 32)
            .contentShape(RoundedRectangle(cornerRadius: Radius.small))
        }
        .buttonStyle(.press(.mark(radius: Radius.small)))
        .accessibilityAddTraits(isOpen ? .isSelected : [])
        .help(Text(verbatim: tab.name))
    }
}

/// The field a tab is renamed in. It is saved with Return, or as the owner
/// goes on elsewhere, and Escape leaves the name as it was.
private struct TabNameField: View {
    let tabs: ArtifactTabs
    let tab: ArtifactTab
    @State private var typed: String
    @FocusState private var typing: Bool

    init(tabs: ArtifactTabs, tab: ArtifactTab) {
        self.tabs = tabs
        self.tab = tab
        _typed = State(initialValue: tab.name)
    }

    var body: some View {
        TextField(text: $typed) { Text(verbatim: TabWords.name.text) }
            .labelsHidden()
            .fieldLook()
            .frame(width: 160)
            .padding(.horizontal, Space.related)
            .accessibilityLabel(Text(verbatim: TabWords.name.text))
            .focused($typing)
            .takesTheKeyboard($typing)
            // The chat beside it would take the keys.
            .takesTheKeyboardFromTheComposer()
            .onSubmit(save)
            .onChange(of: typing) { was, _ in if was { save() } }
            .onExitCommand(perform: tabs.stopNaming)
    }

    private func save() {
        Task { await tabs.name(tab.id, typed) }
    }
}

/// The button that adds a tab, with the menu of what it can hold.
struct AddTabButton: View {
    let tabs: ArtifactTabs
    @State private var open = false

    var body: some View {
        IconButton(.plus, TabWords.add) { open.toggle() }
            .overlay(alignment: .topLeading) {
                if open {
                    PageMenu(close: { open = false }) {
                        ForEach(TabKinds.all, id: \.rawValue) { type in
                            if let words = ArtifactWords.kind(type) {
                                MenuEntry(words, icon: TabKinds.icon(type)) {
                                    open = false
                                    Task { await tabs.add(type) }
                                }
                            }
                        }
                    }
                    .fixedSize()
                    .offset(y: 40)
                }
            }
    }
}

/// Under the row: that a tab was deleted, which can be taken back, and why a
/// change wasn't saved.
struct TabLines: View {
    let tabs: ArtifactTabs

    var body: some View {
        if let problem = tabs.problem {
            line {
                RecordTextView(problem, role: .note)
                Spacer(minLength: 0)
                IconButton(.close, CommentWords.close, size: .small) { tabs.forgetProblem() }
            }
        } else if let deleted = tabs.deleted {
            line {
                RecordTextView(RecordText(TabWords.deleted(deleted.name)), role: .chatDetailText)
                    .lineLimit(1)
                TextLink(CommentWords.undo) { Task { await tabs.undoDelete() } }
                Spacer(minLength: 0)
                IconButton(.close, CommentWords.close, size: .small) { tabs.forgetDeleted() }
            }
        }
    }

    private func line(@ViewBuilder _ content: () -> some View) -> some View {
        HStack(spacing: Space.inCard, content: content)
            .padding(.vertical, Space.inControl)
            .padding(.leading, Space.parts)
            .padding(.trailing, Space.cards)
            .overlay(alignment: .bottom) { Rectangle().fill(Palette.line).frame(height: 1) }
    }
}

/// What a tab can hold.
enum TabKinds {
    static let all: [ArtifactType] = [.document, .sheet, .slides, .page, .whiteboard]

    static func icon(_ type: ArtifactType) -> Icon {
        switch type {
        case .sheet: .table
        case .slides: .slides
        case .page: .webPage
        case .whiteboard: .whiteboard
        default: .page
        }
    }
}

extension TextRole {
    fileprivate static let tab = TextRole(.body, Palette.ink2)
    fileprivate static let openTab = TextRole(.body.semibold, Palette.ink)
}
