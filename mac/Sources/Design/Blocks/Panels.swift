// The two things that open at a page's right. A side panel stands beside a
// chat and pushes it narrower: its details, one step in full, the changes.
// A drawer lies over the right of a place's page, so the board under it stays
// in view: a card opened from the board.

import SwiftUI
import Words

/// A panel beside a chat, with its title and its close control.
public struct SidePanel<Content: View>: View {
    let title: AppWords
    let closeWords: AppWords
    let closeTip: AppWords
    let width: PanelWidth
    let back: PanelBack?
    let close: () -> Void
    let content: Content

    /// The panel: its title, the words VoiceOver says for its close control,
    /// its tooltip, how wide it is, the way back to the panel it was opened
    /// from, what closing does, and its parts.
    public init(
        _ title: AppWords, closeWords: AppWords, closeTip: AppWords, width: PanelWidth = .wide,
        back: PanelBack? = nil, close: @escaping () -> Void,
        @ViewBuilder content: () -> Content
    ) {
        self.title = title
        self.closeWords = closeWords
        self.closeTip = closeTip
        self.width = width
        self.back = back
        self.close = close
        self.content = content()
    }

    /// The title row, then the parts, which scroll when they are long.
    public var body: some View {
        VStack(alignment: .leading, spacing: Space.cards) {
            HStack(spacing: 0) {
                if let back { IconButton(.back, back.words, action: back.action) }
                Text(verbatim: title.text)
                    .textStyle(.title)
                    .foregroundStyle(Palette.ink)
                    .accessibilityAddTraits(.isHeader)
                    .frame(maxWidth: .infinity, alignment: .leading)
                IconButton(.close, closeWords, tip: closeTip, action: close)
            }
            ScrollView {
                VStack(alignment: .leading, spacing: Space.cards) { content }
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
        }
        .padding(.top, Space.inCard)
        .padding(.horizontal, Space.cards)
        .padding(.bottom, Space.cards)
        .frame(width: width.rawValue)
        .frame(maxHeight: .infinity, alignment: .top)
        .background(Palette.sheet)
        .overlay(alignment: .leading) { Rectangle().fill(Palette.line).frame(width: 1) }
        .accessibilityElement(children: .contain)
        .accessibilityLabel(Text(verbatim: title.text))
    }
}

/// How wide a side panel stands.
public enum PanelWidth: CGFloat, Sendable {
    /// Room for a call or a change, before and after.
    case wide = 400
    /// Room for short lines with a number at their end.
    case narrow = 300
}

/// The way from a side panel back to the one it was opened from.
public struct PanelBack {
    let words: AppWords
    let action: () -> Void

    /// What VoiceOver says for the control, and what it does.
    public init(_ words: AppWords, action: @escaping () -> Void) {
        self.words = words
        self.action = action
    }
}

/// A card opened over the right of a place's page, with its title and its
/// close control. The title is often a name the service gave, such as a
/// job's, so the screen hands it in as a view.
public struct Drawer<Title: View, Content: View>: View {
    let title: Title
    let closeWords: AppWords
    let closeTip: AppWords
    let close: () -> Void
    let content: Content
    @FocusState private var focused: Bool

    /// The drawer: its title, the words VoiceOver says for its close
    /// control, its tooltip, what closing does, and its parts.
    public init(
        closeWords: AppWords, closeTip: AppWords, close: @escaping () -> Void,
        @ViewBuilder title: () -> Title,
        @ViewBuilder content: () -> Content
    ) {
        self.title = title()
        self.closeWords = closeWords
        self.closeTip = closeTip
        self.close = close
        self.content = content()
    }

    /// The title row, then the parts, on a card whose shadow falls left over
    /// the page. It takes the keyboard when it opens, so Escape closes it.
    public var body: some View {
        VStack(alignment: .leading, spacing: Space.cards) {
            HStack(spacing: 0) {
                title
                    .textStyle(.title)
                    .foregroundStyle(Palette.ink)
                    .accessibilityAddTraits(.isHeader)
                    .frame(maxWidth: .infinity, alignment: .leading)
                IconButton(.close, closeWords, tip: closeTip, action: close)
            }
            ScrollView {
                VStack(alignment: .leading, spacing: Space.cards) { content }
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
        }
        .padding(.top, Space.cards)
        .padding(.horizontal, Space.cards)
        .padding(.bottom, Space.cards)
        .frame(width: 420)
        .frame(maxHeight: .infinity, alignment: .top)
        .background(Palette.sheet.dropShadow(.drawer))
        .overlay(alignment: .leading) { Rectangle().fill(Palette.line).frame(width: 1) }
        .accessibilityElement(children: .contain)
        .liesOverThePage()
        .focusable()
        .focusEffectDisabled()
        .focused($focused)
        .onAppear { focused = true }
        .onExitCommand(perform: close)
    }
}
