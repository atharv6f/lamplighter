// The switch between the lists of the side menu, one of which is always
// shown. A list can carry a number, such as how many things need the owner,
// and says it while another list is shown too.

import SwiftUI
import Words

/// One list the switch shows.
public struct SideTab<Value: Hashable> {
    let value: Value
    let words: AppWords
    let count: Int
    let live: Bool

    /// The list, its name, and how many things in it wait for the owner. The
    /// number is grey when it was saved as the service stopped, and none is
    /// drawn for 0.
    public init(_ value: Value, _ words: AppWords, count: Int = 0, live: Bool = true) {
        self.value = value
        self.words = words
        self.count = count
        self.live = live
    }
}

/// The lists side by side on one ground, the one shown raised.
public struct SideTabs<Value: Hashable>: View {
    let name: AppWords
    let tabs: [SideTab<Value>]
    let shown: Value
    let show: (Value) -> Void

    /// The switch, called `name` by VoiceOver, its lists, the one shown, and
    /// what pressing one does.
    public init(
        _ name: AppWords, tabs: [SideTab<Value>], shown: Value, show: @escaping (Value) -> Void
    ) {
        self.name = name
        self.tabs = tabs
        self.shown = shown
        self.show = show
    }

    /// The lists. Each takes the room its words need and a share of the rest.
    public var body: some View {
        HStack(spacing: Space.inControl) {
            ForEach(tabs, id: \.value) { tab in
                let isShown = tab.value == shown
                Button {
                    show(tab.value)
                } label: {
                    HStack(spacing: Space.related) {
                        Text(verbatim: tab.words.text)
                            .textStyle(.small.semibold)
                            .foregroundStyle(isShown ? Palette.ink : Palette.ink2)
                        if tab.count > 0 { number(tab) }
                    }
                    .lineLimit(1)
                    .minimumScaleFactor(0.7)
                    .padding(.horizontal, Space.related)
                    .frame(maxWidth: .infinity, minHeight: 24)
                    .background { if isShown { raised } }
                    .contentShape(RoundedRectangle(cornerRadius: Radius.small))
                }
                .buttonStyle(.press(.mark(radius: Radius.small)))
                .accessibilityLabel(Text(verbatim: said(tab)))
                .accessibilityAddTraits(isShown ? .isSelected : [])
            }
        }
        .padding(Space.inControl)
        .background(RoundedRectangle(cornerRadius: Radius.control).fill(Palette.picked))
        .accessibilityElement(children: .contain)
        .accessibilityLabel(Text(verbatim: name.text))
    }

    private func number(_ tab: SideTab<Value>) -> some View {
        Text(verbatim: "\(tab.count)")
            .textStyle(.small.semibold)
            .foregroundStyle(tab.live ? Palette.amberInk : Palette.ink3)
            .padding(.horizontal, Space.related)
            .background(Capsule().fill(tab.live ? Palette.amberBg : Palette.fill))
    }

    private func said(_ tab: SideTab<Value>) -> String {
        tab.count > 0 ? "\(tab.words.text), \(tab.count)" : tab.words.text
    }

    private var raised: some View {
        RoundedRectangle(cornerRadius: Radius.small).fill(Palette.sheet).dropShadow(.card)
    }
}
