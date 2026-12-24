// The permission mode in a composer: the chip that says the mode in use,
// and the list of modes it opens above the composer, as the canvas draws on
// "ChatMode" and "ChatModeOutside". The list is drawn in the window, not as
// the Mac's own menu, so the gallery can draw it open.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The chip, and the list it opens above it.
struct QuestionsModeControl: View {
    let menu: QuestionsModeMenu
    @Binding var isOpen: Bool
    /// What picking a mode does. The list closes first.
    let pick: (PermissionMode) -> Void
    /// Opens the settings' page of rules, or nil where the gate would not
    /// open it, so the link is left out.
    let openPermissions: (() -> Void)?

    var body: some View {
        Button {
            isOpen.toggle()
        } label: {
            QuestionsChipWords(value: menu.chip)
        }
        .buttonStyle(.modeControl)
        .accessibilityHint(Text(verbatim: QuestionsModeWords.chipName.text))
        // The list stands above the chip, its foot a little over the
        // composer's top, so it never covers what is being typed.
        .overlay(alignment: .bottomLeading) {
            if isOpen {
                QuestionsModeList(
                    menu: menu,
                    pick: { mode in
                        isOpen = false
                        pick(mode)
                    },
                    close: { isOpen = false }, openPermissions: openPermissions
                )
                .fixedSize()
                // Moved up by an offset, which leaves the chip's own place
                // alone: an alignment guide on the list was not carried
                // through to the overlay in the chat's composer.
                .offset(y: -questionsModeListLift)
            }
        }
    }
}

/// The chip's words: the app's words for the mode, or a mode this app does
/// not know as its own text.
private struct QuestionsChipWords: View {
    let value: ShownValue

    var body: some View {
        switch value {
        case .words(let words): Text(verbatim: words.text)
        case .notKnown(let text): RecordTextView(text, role: .switchLabel)
        }
    }
}

/// The list of modes: a tick on the one in use, what each lets Lamplighter
/// do, the line on outside text when the chat has read some, and the rule no
/// mode changes, with the link to the rules.
struct QuestionsModeList: View {
    let menu: QuestionsModeMenu
    let pick: (PermissionMode) -> Void
    let close: () -> Void
    let openPermissions: (() -> Void)?

    var body: some View {
        PageMenu(width: .wide, close: close) {
            MenuHeading(QuestionsModeWords.heading)
            ForEach(menu.entries, id: \.mode) { entry in
                QuestionsModeRow(entry: entry) { pick(entry.mode) }
            }
            if let outsideText = menu.outsideText {
                Text(verbatim: outsideText.text)
                    .textStyle(.small)
                    .foregroundStyle(Palette.amberInk)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(.vertical, Space.blocks)
                    .padding(.horizontal, Space.blocks)
                    .background(
                        RoundedRectangle(cornerRadius: Radius.control).fill(Palette.amberBg)
                    )
                    .padding(.top, Space.inControl)
                    .padding(.horizontal, Space.inControl)
                    .padding(.bottom, Space.inControl)
            }
            MenuRule()
            HStack(alignment: .top, spacing: Space.blocks) {
                Phrase(QuestionsModeWords.rule, .groupNote)
                    .frame(maxWidth: .infinity, alignment: .leading)
                if let openPermissions {
                    TextLink(QuestionsModeWords.permissions, action: openPermissions)
                }
            }
            .padding(.top, Space.inControl)
            .padding(.horizontal, Space.blocks)
            .padding(.bottom, Space.related)
        }
    }
}

/// One mode in the list: a tick for the one in use, its name, and what it
/// lets Lamplighter do. The one in use stands on the fill colour.
private struct QuestionsModeRow: View {
    let entry: QuestionsModeEntry
    let pick: () -> Void

    var body: some View {
        Button(action: pick) {
            HStack(alignment: .top, spacing: Space.blocks) {
                // The tick's column keeps its width on every row, so the
                // names stand in one line, as the canvas draws them.
                IconView(.check, size: .size14)
                    .foregroundStyle(Palette.ink)
                    .opacity(entry.isInUse ? 1 : 0)
                    .accessibilityHidden(true)
                    .frame(width: 16, alignment: .leading)
                    .padding(.top, Space.inControl)
                VStack(alignment: .leading, spacing: Space.inControl) {
                    Text(verbatim: entry.name.text)
                        .textStyle(.body.semibold)
                        .foregroundStyle(Palette.ink)
                    Text(verbatim: entry.line.text)
                        .textStyle(.small)
                        .foregroundStyle(Palette.ink3)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            .padding(.vertical, Space.related)
            .padding(.horizontal, Space.blocks)
            .background(
                RoundedRectangle(cornerRadius: Radius.control)
                    .fill(entry.isInUse ? Palette.fill : Color.clear)
            )
            .contentShape(RoundedRectangle(cornerRadius: Radius.control))
        }
        .buttonStyle(.press(.card(radius: Radius.control)))
        .accessibilityAddTraits(entry.isInUse ? .isSelected : [])
        .menuChoice(action: pick)
    }
}

/// The mode chip in the home page's composer: the mode the new chat will
/// start in. Picking one sends nothing; the start sends it with the first
/// message.
struct QuestionsHomeModePart: View {
    let context: ScreenContext
    @Environment(\.homeStartState) private var start

    var body: some View {
        if let start {
            QuestionsNewChatMode(
                mode: Binding {
                    start.mode
                } set: {
                    start.mode = $0
                }, context: context)
        }
    }
}

/// The mode chip of a chat not yet started: the mode picked, or the owner's
/// default until one is, once it is read.
struct QuestionsNewChatMode: View {
    @Binding var mode: PermissionMode?
    let context: ScreenContext
    @State private var isOpen = false

    var body: some View {
        Group {
            if let inUse = mode ?? ownersDefault {
                QuestionsModeControl(
                    menu: questionsModeMenu(inUse: inUse, readOutside: false), isOpen: $isOpen,
                    pick: { mode = $0 },
                    openPermissions: questionsOpener(.settings(.permissions), context: context))
            }
        }
        .task { await context.source.loader.open(Calls.settingsGet, SettingsGetParams()) }
        .onDisappear { context.source.loader.close(Calls.settingsGet, SettingsGetParams()) }
    }

    /// The mode a new chat starts in, from the owner's settings, once read.
    private var ownersDefault: PermissionMode? {
        guard
            case .loaded(let answer) = context.source.loader.state(
                Calls.settingsGet, SettingsGetParams())
        else { return nil }
        return answer.settings.defaultMode
    }
}

/// How far the list's foot stands above the chip's: past the rest of the
/// composer above the chip, and a gap, so the list sits over the composer
/// as the canvas draws it.
let questionsModeListLift: CGFloat = 96

/// What opens a route from a page of this area, or nil when the service
/// lacks what the route needs, so the control that leads there is left out.
/// Every route counts as built here, as in a picture: a route this build
/// has no view for says it needs a newer Lamplighter when opened.
@MainActor func questionsOpener(_ route: Route, context: ScreenContext) -> (() -> Void)? {
    let offered = Set(context.source.store.facts?.hello.capabilities ?? [])
    guard
        gate(route.name, lines: areaLines, offered: offered, built: Set(RouteName.allCases))
            != .needsNewer
    else { return nil }
    return { context.navigation.open(route) }
}
