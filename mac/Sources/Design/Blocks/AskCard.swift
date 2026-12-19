// A question card: what is asked, the exact action, why it is asked, the
// controls, and perhaps the rule that asked it with "I did not expect this".
// Every part but the frame is a view the screen hands in, since a question's
// words come from the service as records.

import SwiftUI
import Words

/// An open question, in its card.
public struct AskCard<Title: View, Exact: View, Why: View, Actions: View, Foot: View>: View {
    let title: Title
    let exact: Exact
    let why: Why
    let actions: Actions
    let foot: Foot

    /// The card, each part handed in. The foot may be left out.
    public init(
        @ViewBuilder title: () -> Title,
        @ViewBuilder exact: () -> Exact,
        @ViewBuilder why: () -> Why,
        @ViewBuilder actions: () -> Actions,
        @ViewBuilder foot: () -> Foot = { EmptyView() }
    ) {
        self.title = title()
        self.exact = exact()
        self.why = why()
        self.actions = actions()
        self.foot = foot()
    }

    /// The card.
    public var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            HStack(spacing: 12) {
                Dot(.needs, size: .size9)
                title.role(.askTitle)
            }
            exact
            why.role(.askWhy)
            actions
            if Foot.self != EmptyView.self {
                foot
                    .padding(.top, 14)
                    .overlay(alignment: .top) { Rectangle().fill(Palette.line).frame(height: 1) }
            }
        }
        .padding(.vertical, 22)
        .padding(.horizontal, 24)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: Radius.r18).fill(Palette.bg))
        .overlay(RoundedRectangle(cornerRadius: Radius.r18).strokeBorder(Palette.line))
        .dropShadow(.card)
    }
}

/// The foot of a question card: the rule that asked, and the owner's way to
/// say the question was not expected.
public struct AskFoot<Rule: View>: View {
    let rule: Rule
    let control: AppWords
    let notExpected: () -> Void

    /// The foot: the control's words, "I did not expect this", the rule's
    /// words, and what pressing the control does.
    public init(
        control: AppWords, @ViewBuilder rule: () -> Rule, notExpected: @escaping () -> Void
    ) {
        self.rule = rule()
        self.control = control
        self.notExpected = notExpected
    }

    /// The rule, then the underlined control.
    public var body: some View {
        FlowRow(spacing: 16) {
            rule.role(.askRule)
            Button(action: notExpected) {
                Text(verbatim: control.text)
                    .textStyle(.ui(.size13, line: .line20))
                    .underline()
                    .foregroundStyle(Palette.ink3)
                    .fixedSize()
            }
            .buttonStyle(.press(.link))
        }
    }
}

/// A question that has ended: one line with the action and how it ended.
public struct AskedLine<Title: View, How: View>: View {
    let title: Title
    let how: How
    @Environment(\.ground) private var ground

    /// The line.
    public init(@ViewBuilder title: () -> Title, @ViewBuilder how: () -> How) {
        self.title = title()
        self.how = how()
    }

    /// A quiet dot beside the action, then how it ended. A long action
    /// wraps beside the dot, which stays on its first line.
    public var body: some View {
        HStack(alignment: .top, spacing: 10) {
            // The dot's frame is one line high, so it sits on the first line.
            Dot(.idle, size: .size7).frame(height: LineHeight.line22.rawValue)
            FlowRow(spacing: 10) {
                title
                    .textStyle(.ui(.size14, .medium, line: .line22))
                    .foregroundStyle(ground == .night ? Palette.ntext2 : Palette.ink2)
                how
                    .textStyle(.ui(.size14, line: .line22))
                    .foregroundStyle(ground == .night ? Palette.ntext2 : Palette.ink3)
            }
        }
    }
}
