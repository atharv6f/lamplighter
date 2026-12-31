// The skills' parts in a chat. Over the composer, the list a "/" opens, and
// in the composer the skill picked for the next message ("ChatSkillPick").
// The home page's composer has the same two, for a chat's first message.
// On the card of a question that saves a skill, the skill's text, and by
// the card "Write it yourself", "All skills" and "Put it in use now, without
// a trial" ("SkillNew", "SkillUnmeasured").
//
// The canvas draws the two links above the card and the control on it, by
// its answers. A body on the card is made once with no way to open a page,
// and the chat hands the question on as its own item, whose parts are drawn
// under the card: so all three sit there, as the jobs' links do.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

extension SkillsViews {
    /// The list over the composer.
    @MainActor static let pickList = PartViewLine(line: SkillsRoutes.pickList) { context in
        AnyView(SkillsPickList(context: context))
    }

    /// The skill picked, in the composer.
    @MainActor static let picked = PartViewLine(line: SkillsRoutes.picked) { _ in
        AnyView(SkillsPicked())
    }

    /// The list over the home page's composer.
    @MainActor static let homePickList = PartViewLine(line: SkillsRoutes.homePickList) {
        context in
        AnyView(SkillsHomePickList(context: context))
    }

    /// The skill picked, in the home page's composer.
    @MainActor static let homePicked = PartViewLine(line: SkillsRoutes.homePicked) { _ in
        AnyView(SkillsHomePicked())
    }

    /// The links and the control by the card.
    @MainActor static let byTheCard = PartViewLine(line: SkillsRoutes.byTheCard) { context in
        AnyView(SkillsByTheCard(context: context))
    }

    /// The skill's text on the card.
    @MainActor static let cardBody = CardBodyLine(
        line: SkillsRoutes.cardBodyPart, field: .skill
    ) { question, _ in
        let body = SkillsCardBody(question: question)
        return CardBody(part: body, view: AnyView(SkillsCardBodyView(skill: body)))
    }
}

/// The list of skills a "/" opens over a chat's composer. A pick goes with
/// the owner's next message; the list sends nothing.
struct SkillsPickList: View {
    let context: ScreenContext
    @Environment(\.chatPart) private var chat

    var body: some View {
        if let chat {
            SkillsPickOver(picking: chat.chat, context: context)
        }
    }
}

/// The same list over the home page's composer: a pick goes with the
/// chat's first message.
struct SkillsHomePickList: View {
    let context: ScreenContext
    @Environment(\.homeStartState) private var start

    var body: some View {
        if let start {
            SkillsPickOver(picking: start, context: context)
        }
    }
}

/// The list over a composer while its draft is a "/" and one word.
private struct SkillsPickOver: View {
    let picking: any SkillPicking
    let context: ScreenContext
    /// What was typed when the owner closed the list. It opens again once they
    /// type on.
    @State private var closedAt: String?

    var body: some View {
        if let typed = skillPickQuery(picking.draft), typed != closedAt {
            // The host lays the list over the composer's top edge. A line of
            // no height there carries the card above it, foot down, so the
            // typed "/" stays in sight. An alignment guide on the card would
            // not reach the composer through the part host.
            Color.clear
                .frame(width: 420, height: 0)
                .overlay(alignment: .bottomLeading) {
                    SkillsPickCard(
                        typed: typed, picking: picking, context: context,
                        close: { closedAt = typed }
                    )
                    .padding(.bottom, Space.blocks)
                    .fixedSize(horizontal: false, vertical: true)
                    // Typed anew later, the same word opens the list.
                    .onAppear { closedAt = nil }
                }
        }
    }
}

/// The list's card, which holds the read of the skills while it is open.
private struct SkillsPickCard: View {
    let typed: String
    let picking: any SkillPicking
    let context: ScreenContext
    let close: () -> Void
    /// The row that Return picks.
    @State private var highlighted = 0

    var body: some View {
        let loader = context.source.loader
        let read = skillsPickRead(
            loader.state(Calls.skillList, SkillListParams()), typed: typed)
        let shape = RoundedRectangle(cornerRadius: Radius.card)
        VStack(alignment: .leading, spacing: Space.inControl) {
            Phrase(SkillsWords.useASkill, .groupNote)
                .padding(.horizontal, Space.blocks)
                .padding(.vertical, Space.related)
            SkillsShown(
                read: read,
                tryAgain: { Task { await loader.tryAgain(Calls.skillList, SkillListParams()) } }
            ) { rows in
                if rows.isEmpty {
                    Phrase(SkillsWords.noSkillFits, .itemDetail).padding(Space.blocks)
                }
                ForEach(Array(rows.enumerated()), id: \.offset) { index, row in
                    SkillsPickRowView(row: row, isHighlighted: index == highlighted) {
                        picking.pick(row.name)
                    }
                }
            }
            Rectangle().fill(Palette.line2).frame(height: 1).padding(.vertical, Space.related)
            HStack(spacing: Space.blocks) {
                Phrase(SkillsWords.pickFoot, .note)
                Spacer(minLength: 0)
                if context.opens(.skills) {
                    ChatLink(SkillsWords.allSkills) { context.navigation.openTop(.skills) }
                }
            }
            .padding(.horizontal, Space.blocks)
            .padding(.bottom, Space.inControl)
        }
        .padding(Space.related)
        .frame(width: 420, alignment: .leading)
        .background(shape.fill(Palette.sheet).dropShadow(.card))
        .overlay(shape.strokeBorder(Palette.line))
        .liesOverThePage()
        .holdingRead(Calls.skillList, SkillListParams(), in: loader)
        .onChange(of: typed) { highlighted = 0 }
        .takesListKeys(
            close: close, move: { move($0, in: read) },
            press: skillsReturn(read, highlighted: highlighted, picking: picking))
    }

    private func move(_ step: Int, in read: SkillsRead<[SkillPickRow]>) {
        guard case .shown(let rows) = read else { return }
        highlighted = highlightMoved(highlighted, by: step, among: rows.count) ?? 0
    }
}

/// One skill the list offers: its name and its one line.
private struct SkillsPickRowView: View {
    let row: SkillPickRow
    let isHighlighted: Bool
    let pick: () -> Void

    var body: some View {
        Button(action: pick) {
            VStack(alignment: .leading, spacing: Space.inControl) {
                RecordTextView(RecordText(row.name.rawValue), role: .itemTitle)
                MarkedTextView(
                    inRow: row.description, role: .itemDetail,
                    outsideLabel: ShellWords.fromOutside)
            }
            .padding(.horizontal, Space.blocks)
            .padding(.vertical, Space.blocks)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(
                RoundedRectangle(cornerRadius: Radius.control).fill(
                    isHighlighted ? Palette.fill : .clear)
            )
            .contentShape(Rectangle())
        }
        .buttonStyle(.press(.card(radius: Radius.control)))
        .accessibilityAddTraits(isHighlighted ? .isSelected : [])
    }
}

/// In a chat's composer, the skill picked for the next message, and the
/// control that drops it.
struct SkillsPicked: View {
    @Environment(\.chatPart) private var chat

    var body: some View {
        if let open = chat?.chat {
            SkillsPickedLine(picking: open)
        }
    }
}

/// The same in the home page's composer, for the chat's first message.
struct SkillsHomePicked: View {
    @Environment(\.homeStartState) private var start

    var body: some View {
        if let start {
            SkillsPickedLine(picking: start)
        }
    }
}

/// The skill picked, while there is one, and the control that drops it.
private struct SkillsPickedLine: View {
    let picking: any SkillPicking

    var body: some View {
        if let skill = picking.pickedSkill {
            HStack(spacing: Space.related) {
                Phrase(SkillsWords.pickedFor, .said)
                RecordTextView(RecordText(skill.rawValue), role: .said)
                IconButton(.close, SkillsWords.dropPick, size: .small) {
                    picking.pickedSkill = nil
                }
            }
        }
    }
}

/// The skill's text on its question's card, as it came.
struct SkillsCardBodyView: View {
    let skill: SkillsCardBody

    var body: some View {
        if let text = skill.text {
            MarkedTextView(text, role: .exact, outsideLabel: ShellWords.fromOutside)
        }
    }
}

/// "Write it yourself", "All skills", and "Put it in use now, without a
/// trial" with the lines after its act, under the card of a question that
/// saves a skill.
struct SkillsByTheCard: View {
    let context: ScreenContext
    @Environment(\.chatItem) private var item
    @State private var unmeasured: SkillUnmeasured

    init(context: ScreenContext) {
        self.context = context
        _unmeasured = State(
            initialValue: SkillUnmeasured(
                acts: context.acts, suggestion: skillsLocalSuggestion(context.local)))
    }

    var body: some View {
        if case .question(let question) = item, question.proposesSkill != nil {
            VStack(alignment: .leading, spacing: Space.blocks) {
                HStack(spacing: Space.inCard) {
                    if context.opens(.newSkill) {
                        ChatLink(SkillsWords.writeItYourself) { context.navigation.open(.newSkill) }
                    }
                    if context.opens(.skills) {
                        ChatLink(SkillsWords.allSkills) { context.navigation.openTop(.skills) }
                    }
                    ChatLink(SkillsWords.putInUseNow) { Task { await unmeasured.press() } }
                        .disabled(unmeasured.control == nil)
                }
                if let off = unmeasured.offBecause { Phrase(off, .note) }
                if let control = unmeasured.control {
                    PageActAfter(control: control, zone: context.zone) {
                        Task { await unmeasured.press() }
                    }
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .onDisappear { unmeasured.control?.leave() }
        }
    }
}

/// The suggestion a fixture of the scripted link names for the control, or
/// none, as on a live service.
private func skillsLocalSuggestion(_ local: [String: Json]) -> (id: ConfigId, rev: Rev)? {
    guard case .string(let id) = local["skills.unmeasured_candidate"],
        case .string(let rev) = local["skills.unmeasured_candidate_rev"]
    else { return nil }
    return (ConfigId(rawValue: id), Rev(rawValue: rev))
}
