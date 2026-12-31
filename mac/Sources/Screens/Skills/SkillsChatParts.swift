// The skills' parts in a chat. Over the composer, the list a "/" opens, and
// in the composer the skill picked for the next message ("ChatSkillPick").
// The home page's composer has the same two, for a chat's first message.
// On the card of a question that makes a skill, the line that says when it is
// used, and its text behind a press ("SkillNew").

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

    /// The skill on the card.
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

    var body: some View {
        if let typed = skillPickQuery(picking.draft) {
            // The host lays the list over the composer's top edge. A line of
            // no height there carries the card above it, foot down, so the
            // typed "/" stays in sight. An alignment guide on the card would
            // not reach the composer through the part host.
            Color.clear
                .frame(width: 420, height: 0)
                .overlay(alignment: .bottomLeading) {
                    SkillsPickCard(typed: typed, picking: picking, context: context)
                        .padding(.bottom, Space.blocks)
                        .fixedSize(horizontal: false, vertical: true)
                }
        }
    }
}

/// The list's card, which holds the read of the skills while it is open.
private struct SkillsPickCard: View {
    let typed: String
    let picking: any SkillPicking
    let context: ScreenContext

    var body: some View {
        let loader = context.source.loader
        let shape = RoundedRectangle(cornerRadius: Radius.card)
        VStack(alignment: .leading, spacing: Space.inControl) {
            Phrase(SkillsWords.useASkill, .groupNote)
                .padding(.horizontal, Space.blocks)
                .padding(.vertical, Space.related)
            SkillsShown(
                read: skillsPickRead(
                    loader.state(Calls.skillList, SkillListParams()), typed: typed),
                tryAgain: { Task { await loader.tryAgain(Calls.skillList, SkillListParams()) } }
            ) { rows in
                if rows.isEmpty {
                    Phrase(SkillsWords.noSkillFits, .itemDetail).padding(Space.blocks)
                }
                ForEach(Array(rows.enumerated()), id: \.offset) { index, row in
                    SkillsPickRowView(row: row, isFirst: index == 0) { picking.pick(row.name) }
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
    }
}

/// One skill the list offers: its name and its one line. The first is
/// drawn as the one a press would pick first.
private struct SkillsPickRowView: View {
    let row: SkillPickRow
    let isFirst: Bool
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
                RoundedRectangle(cornerRadius: Radius.control).fill(isFirst ? Palette.fill : .clear)
            )
            .contentShape(Rectangle())
        }
        .buttonStyle(.press(.card(radius: Radius.control)))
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
            LinkChipFace(icon: .book) {
                Phrase(SkillsWords.pickedFor, .linkChipDetail)
                RecordTextView(RecordText(skill.rawValue), role: .linkChip)
                IconButton(.close, SkillsWords.dropPick, size: .small) {
                    picking.pickedSkill = nil
                }
            }
        }
    }
}

/// A new skill on its question's card. The card's heading has its name.
struct SkillsCardBodyView: View {
    @Bindable var skill: SkillsCardBody

    var body: some View {
        if let text = skill.text {
            VStack(alignment: .leading, spacing: Space.inCard) {
                if let usedWhen = skill.usedWhen {
                    MarkedTextView(usedWhen, role: .exact, outsideLabel: ShellWords.fromOutside)
                }
                TextLink(skill.showsText ? SkillsWords.hideItsText : SkillsWords.showItsText) {
                    skill.showsText.toggle()
                }
                if skill.showsText {
                    MarkedTextView(text, role: .exact, outsideLabel: ShellWords.fromOutside)
                }
            }
        }
    }
}
