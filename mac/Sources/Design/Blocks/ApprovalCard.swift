// The card that asks for an approval: a title, at its right perhaps what
// changes it and the menu of what is seldom needed, the thing itself, and one
// row of buttons. The body is the action, so the card needs no words of its
// own about it.

import SwiftUI
import Words

/// A request for an approval, in its card.
public struct ApprovalCard<Title: View, Menu: View, Content: View, Actions: View>: View {
    let title: Title
    let menu: Menu
    let content: Content
    let actions: Actions

    /// The card, each part handed in.
    public init(
        @ViewBuilder title: () -> Title,
        @ViewBuilder menu: () -> Menu = { EmptyView() },
        @ViewBuilder content: () -> Content,
        @ViewBuilder actions: () -> Actions
    ) {
        self.title = title()
        self.menu = menu()
        self.content = content()
        self.actions = actions()
    }

    /// The card.
    public var body: some View {
        VStack(alignment: .leading, spacing: Space.inCard) {
            // By the top: a title that can be selected has no baseline to line up by.
            HStack(alignment: .top, spacing: Space.related) {
                title.role(.askTitle).frame(maxWidth: .infinity, alignment: .leading)
                menu
            }
            content
            actions
        }
        .padding(Space.cards)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: Radius.card).fill(Palette.sheet))
        .overlay(RoundedRectangle(cornerRadius: Radius.card).strokeBorder(Palette.line))
        .dropShadow(.card)
    }
}

/// The buttons of a card: perhaps one that is no answer at the left, the answers at
/// the right with the main one last.
public struct ApprovalButtons<Leading: View, Answers: View>: View {
    let leading: Leading
    let answers: Answers

    /// The row, each side handed in.
    public init(
        @ViewBuilder leading: () -> Leading = { EmptyView() },
        @ViewBuilder answers: () -> Answers
    ) {
        self.leading = leading()
        self.answers = answers()
    }

    /// The row. The answers go on a line of their own where the card is narrow.
    public var body: some View {
        ViewThatFits(in: .horizontal) {
            HStack(spacing: Space.related) {
                leading
                Spacer(minLength: Space.blocks)
                answers
            }
            VStack(alignment: .trailing, spacing: Space.related) {
                HStack(spacing: Space.related) { answers }
                leading
            }
            .frame(maxWidth: .infinity, alignment: .trailing)
        }
    }
}

/// A box to tick, with what it is for beside it.
public struct TickRow<Label: View>: View {
    @Binding var isOn: Bool
    let label: Label
    @Environment(\.isEnabled) private var isEnabled

    /// The box and its label.
    public init(isOn: Binding<Bool>, @ViewBuilder label: () -> Label) {
        _isOn = isOn
        self.label = label()
    }

    /// The row. A press anywhere on it ticks the box or takes the tick away.
    public var body: some View {
        Button {
            isOn.toggle()
        } label: {
            HStack(alignment: .firstTextBaseline, spacing: Space.blocks) {
                box
                label.frame(maxWidth: .infinity, alignment: .leading)
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.press(.link))
        .accessibilityAddTraits(.isToggle)
        .accessibilityValue(Text(verbatim: isOn ? "1" : "0"))
    }

    private var box: some View {
        TickBox(isTicked: isOn)
            .opacity(isEnabled ? 1 : 0.5)
            .alignmentGuide(.firstTextBaseline) { $0[.bottom] - 4 }
    }
}
