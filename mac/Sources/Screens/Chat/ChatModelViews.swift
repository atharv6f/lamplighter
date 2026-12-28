// A chat's menu, and the chat's own model in it: the model that answers with
// a tick, and the list to pick another from, which opens in place of the
// menu's entries.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

extension ChatViews {
    /// The chat's own model, in its menu.
    @MainActor static let modelMenu = PartViewLine(line: ChatRoutes.modelMenu) { context in
        AnyView(ChatModelPart(context: context))
    }
    /// The model of a chat not yet started.
    @MainActor static let homeModel = PartViewLine(line: ChatRoutes.homeModel) { context in
        AnyView(HomeModelPart(context: context))
    }
    /// What came of setting it.
    @MainActor static let modelCard = PartViewLine(line: ChatRoutes.modelCard) { context in
        AnyView(ChatModelCardPart(context: context))
    }
}

/// The menu of a chat's head: the entries other areas plug in, or the list
/// of models while it is open.
struct ChatHeadMenu: View {
    let chat: OpenChat
    let parts: [PartLine]
    let context: ScreenContext
    let close: () -> Void

    var body: some View {
        @Bindable var model = chat.model
        let list =
            model.isListOpen
            ? context.source.chatModels(of: chat.session, typed: model.typed) : nil
        PageMenu(width: list == nil ? .regular : .wide, close: close) {
            if let list {
                MenuBack(ChatModelWords.title) { model.closeList() }
                ModelPickRows(list: list, typed: $model.typed) { pick in
                    let standard = context.source.chatModelMenu(of: chat.session)?.standardName
                    close()
                    Task { await model.pick(pick, standard: standard) }
                }
            } else {
                PartsHost(kind: .chatMenu, plugged: parts, context: context)
            }
        }
        // The menu closed: it opens again at its entries.
        .onDisappear { model.closeList() }
    }
}

/// The models in the menu: the one a chat has with none of its own, the
/// chat's own, and the way to another.
private struct ChatModelPart: View {
    let context: ScreenContext
    @Environment(\.chatPart) private var part

    var body: some View {
        if let part, let shown = context.source.chatModelMenu(of: part.session) {
            let model = part.chat.model
            MenuHeading(ChatModelWords.title)
            Group {
                let useStandard = {
                    part.closeMenu()
                    guard shown.own != nil else { return }
                    Task {
                        await model.pick(
                            .named(shown.standardName), standard: shown.standardName)
                    }
                }
                Button(action: useStandard) {
                    row(shown.standard, isMain: true, isChosen: shown.own == nil)
                }
                .buttonStyle(.press(.row))
                .accessibilityAddTraits(shown.own == nil ? .isSelected : [])
                .menuChoice(action: useStandard)
                if let own = shown.own {
                    Button(action: part.closeMenu) {
                        row(own, isMain: false, isChosen: true)
                    }
                    .buttonStyle(.press(.row))
                    .accessibilityAddTraits(.isSelected)
                    .menuChoice { part.closeMenu() }
                }
                MenuEntry(ChatModelWords.another, mark: .opens) { model.openList() }
            }
            .disabled(!shown.canChange || model.set == nil || model.set?.state == .sending)
            MenuRule()
        }
    }

    private func row(_ name: RecordText, isMain: Bool, isChosen: Bool) -> some View {
        HStack(spacing: 0) {
            RecordTextView(name, role: .menuEntry)
            if isMain { Phrase(ChatModelWords.main, .menuEntry) }
            Spacer(minLength: Space.blocks)
            if isChosen { IconView(.check, size: .size14).foregroundStyle(Palette.ink) }
        }
        .lineLimit(1)
        .padding(.vertical, Space.related)
        .padding(.horizontal, Space.blocks)
        .contentShape(RoundedRectangle(cornerRadius: Radius.small))
    }
}

/// Under the message box of the home page: the model the new chat will use, a
/// button that opens the list to pick another.
private struct HomeModelPart: View {
    let context: ScreenContext
    @Environment(\.homeStartState) private var start

    var body: some View {
        // Each start is a chat of its own, with its own picks.
        if let start { HomeModelLine(start: start, context: context).id(ObjectIdentifier(start)) }
    }
}

private struct HomeModelLine: View {
    let start: HomeStart
    let context: ScreenContext
    @State private var own: OwnModelPick
    /// The height the list's rows scroll past, so that it ends in the window.
    @State private var tallest = ModelPickRows.tallest

    init(start: HomeStart, context: ScreenContext) {
        self.start = start
        self.context = context
        let own = OwnModelPick(acts: context.acts, loader: context.source.loader) { name in
            start.model = name
        }
        // A picture's fixture may hold the list open.
        if context.local["home.picking_model"] == .bool(true) { own.adding.flipList(of: .main) }
        _own = State(initialValue: own)
    }

    var body: some View {
        let adding = own.adding
        if let shown = context.source.loader.startModel(
            own: start.model, typed: adding.typed)
        {
            VStack(spacing: Space.blocks) {
                ModelInUseButton(name: shown.model, onThisMac: shown.onThisMac) {
                    adding.flipList(of: .main)
                }
                .disabled(start.control == nil)
                .onGeometryChange(for: CGFloat?.self) {
                    $0.bounds(of: .scrollView)?.maxY
                } action: { pageEnd in
                    if let pageEnd { tallest = Self.tallest(over: pageEnd) }
                }
                // Under the line, so what is typed stays in sight.
                .overlay(alignment: .top) {
                    if adding.picking != nil {
                        ModelPickMenu(list: shown.list, presses: adding, tallest: tallest) {
                            pick in
                            adding.closeList()
                            Task { await own.pick(pick, standard: shown.standardName) }
                        }
                        .offset(y: Space.parts)
                    }
                }
                .zIndex(1)
                ModelUseAfter(presses: adding, zone: context.zone)
            }
            .frame(maxWidth: .infinity)
            .onChange(of: adding.isGiven) { Task { await own.added() } }
            .onChange(of: adding.isGiving) { start.waitsForModel = adding.isGiving }
            .onDisappear { adding.leave() }
        }
    }

    /// The rows' height that fits over the page's end, `pageEnd` under the
    /// line's top: less the list's place, its search box and headings, and
    /// some space under it. Three rows are kept in the smallest window.
    private static func tallest(over pageEnd: CGFloat) -> CGFloat {
        min(max(pageEnd - 136, 96), ModelPickRows.tallest)
    }
}

/// "Using" and a model's name, with the mark that it opens a list.
struct ModelInUseButton: View {
    let name: RecordText
    let onThisMac: Bool
    let open: () -> Void
    @Environment(\.ground) private var ground

    var body: some View {
        let role = TextRole.note.on(ground)
        Button(action: open) {
            HStack(spacing: Space.inControl) {
                if onThisMac { mark(.thisMac, size: .size14) }
                HStack(spacing: 0) {
                    Phrase(ChatModelWords.using, role)
                    RecordTextView(name, role: role)
                    if onThisMac { Phrase(ChatModelWords.onThisMac, role) }
                }
                mark(.down, size: .size12)
            }
            .lineLimit(1)
        }
        .buttonStyle(.press(.link))
    }

    private func mark(_ icon: Icon, size: IconSize) -> some View {
        IconView(icon, size: size)
            .foregroundStyle(ground == .night ? Palette.ntext2 : Palette.ink3)
    }
}

/// Above the message box: a refusal, or the card that asks about a model new
/// to the settings. The menu has closed by then.
private struct ChatModelCardPart: View {
    let context: ScreenContext
    @Environment(\.chatPart) private var part

    var body: some View {
        if let part {
            let model = part.chat.model
            if let asked = model.asked {
                WholeChatIsSent(asked: asked, chat: part.chat, context: context)
            }
            ModelUseAfter(presses: model.own.adding, zone: context.zone)
            if let set = model.set {
                SettingsActAfter(
                    control: set, zone: context.zone, confirm: { await set.pressConfirming() })
            }
        }
    }
}

/// The card before a chat on this Mac is given a paid model: whom the whole
/// chat is sent to, and the other things on this Mac that go with it.
private struct WholeChatIsSent: View {
    let asked: PickToConfirm
    let chat: OpenChat
    let context: ScreenContext

    var body: some View {
        ComposerNote {
            AccountLineView(SendingWords.wholeChat(to: asked.paid), role: .itemTitle)
            if let also = keptThingsRead(context.links(of: chat.session)) {
                JobsLineView(also, role: .note)
            }
        } actions: {
            Button(SendingWords.cancel.text) { chat.model.keep() }
                .buttonStyle(.canvas(.line, height: .small))
            Button {
                Task { await chat.model.sendOut() }
            } label: {
                // One plain text, which takes the button's own colour.
                Text(
                    AttributedString(NoAnswerWords.use.text)
                        + RecordTextView.drawn(asked.paid.model)
                )
                .lineLimit(1)
            }
            .buttonStyle(.canvas(.ink, height: .small))
        }
    }
}
