// The page "Skills": a card for each skill that waits for the owner, then a
// tile for each one that works. A card's button and a tile open the skill, or
// the suggestion it is part of. "Add a skill" opens the form.
// In the box at the foot the owner says a skill in their own words, and
// Lamplighter writes it in that chat.
//
// That box opens with "New skill:" in it. Given a line such as "Packing lists:
// heavy things first", a model on this Mac offered no skill in any of 9 chats and
// mostly saved a fact. With those words before it, it offered one in all 9.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The page "Skills".
struct SkillsPage: View {
    let context: ScreenContext

    /// The route's view line.
    static let line = ViewLine(route: .skills) { _, _, context in
        AnyView(SkillsPage(context: context))
    }

    var body: some View {
        let loader = context.source.loader
        let state = skillsListState(
            skills: loader.state(Calls.skillList, SkillListParams()),
            candidates: loader.state(Calls.candidateList, CandidateListParams()))
        PlacePage(
            SkillsWords.skills,
            action: {
                HStack(spacing: Space.blocks) {
                    DashboardLink(view: .skills, context: context)
                    if context.opens(.newSkill) {
                        Button(action: { context.navigation.open(.newSkill) }) {
                            Text(verbatim: SkillsWords.newSkill.text)
                        }
                        .buttonStyle(.canvas(.line))
                        .off(context.acts == nil ? ActWords.notRunning : nil)
                    }
                }
            },
            foot: {
                ListPageChatBox(
                    SkillsWords.sayASkill, beginning: SkillsWords.newSkillIs, context: context)
            }
        ) {
            SkillsShown(read: state.skills, tryAgain: tryAgain) { shelf in
                if let none = state.noSkills {
                    Phrase(none, .lead)
                } else {
                    shown(shelf)
                }
            }
        }
        .holdingRead(Calls.skillList, SkillListParams(), in: loader)
        .holdingRead(Calls.candidateList, CandidateListParams(), in: loader)
    }

    private func shown(_ shelf: SkillsShelf) -> some View {
        VStack(alignment: .leading, spacing: Space.cards) {
            ForEach(shelf.cards) { SkillsCardView(card: $0, context: context) }
            TileGrid(items: shelf.tiles, columns: 3) { SkillsTileView(tile: $0, context: context) }
        }
    }

    private func tryAgain() {
        let loader = context.source.loader
        Task {
            await loader.tryAgain(Calls.skillList, SkillListParams())
            await loader.tryAgain(Calls.candidateList, CandidateListParams())
        }
    }
}

/// A skill that waits: why, what it does, and the button that opens it.
private struct SkillsCardView: View {
    let card: SkillsCard
    let context: ScreenContext

    var body: some View {
        HStack(alignment: .center, spacing: Space.inCard) {
            VStack(alignment: .leading, spacing: Space.inControl) {
                RecordTextView(card.name, role: .skillTitle)
                ShownValueView(card.why, role: .itemDetail)
                if card.readOutside { Phrase(SkillsWords.afterOutside, .itemDetail) }
                MarkedTextView(
                    card.detail, role: .itemDetail, outsideLabel: ShellWords.fromOutside)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            if let route = card.opens, context.opens(route) {
                Button(action: { context.navigation.open(route) }) {
                    Text(verbatim: SkillsWords.look.text)
                }
                .buttonStyle(.canvas(.line, height: .small))
            }
        }
        .onWhiteSheet(padding: Space.cards)
    }
}

/// One skill's tile: its name and what it does. The whole tile is pressed.
private struct SkillsTileView: View {
    let tile: SkillsTile
    let context: ScreenContext

    var body: some View {
        TileButton(isOpen: context.opens(tile.opens)) {
            context.navigation.open(tile.opens)
        } words: {
            // A long name ends before the menu's dots, which stand beside it.
            RecordTextView(tile.name, role: .skillTitle).padding(.trailing, Space.inCard)
            // Text that can be selected would take the press from the tile.
            MarkedTextView(
                inRow: tile.description, role: .itemDetail, outsideLabel: ShellWords.fromOutside)
            Spacer(minLength: 0)
            if let standing = tile.standing { ShownValueView(standing, role: .note) }
        }
        // One being tried opens its suggestion, which has its own way out.
        .deletable(
            tile.opens == .skill(tile.id) && context.canDelete(by: Calls.skillRemove),
            at: .topTrailing, inset: Space.blocks
        ) { context.askToDelete(skill: tile.id) }
    }
}

extension TextRole {
    /// A skill's name on its tile and its card.
    fileprivate static let skillTitle = TextRole(.brand, Palette.ink)
}
