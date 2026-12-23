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
                Button {
                    part.closeMenu()
                    guard shown.own != nil else { return }
                    Task { await model.useStandard() }
                } label: {
                    row(shown.standard, isMain: shown.isMain, isChosen: shown.own == nil)
                }
                .buttonStyle(.press(.row))
                .accessibilityAddTraits(shown.own == nil ? .isSelected : [])
                if let own = shown.own {
                    Button {
                        part.closeMenu()
                    } label: {
                        row(own, isMain: false, isChosen: true)
                    }
                    .buttonStyle(.press(.row))
                    .accessibilityAddTraits(.isSelected)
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

/// Above the message box: a refusal, or the card that asks about a model new
/// to the settings. The menu has closed by then.
private struct ChatModelCardPart: View {
    let context: ScreenContext
    @Environment(\.chatPart) private var part

    var body: some View {
        if let part {
            let model = part.chat.model
            ModelUseAfter(presses: model.adding, zone: context.zone)
            if let set = model.set {
                SettingsActAfter(
                    control: set, zone: context.zone, confirm: { await set.pressConfirming() })
            }
        }
    }
}
