// The chips of what a message links: in the composer before it is sent, each
// with a mark that takes it out, and over the message once it is. And the
// lines under the draft about them.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The things linked in a draft, over the composer's field.
struct DraftLinksRow: View {
    let links: DraftLinks
    let loader: ReadLoader

    var body: some View {
        if !links.all.isEmpty {
            LinkChipsRow(links: links.all, loader: loader, remove: links.remove)
        }
    }
}

/// A row of chips of things not yet sent.
struct LinkChipsRow: View {
    let links: [DraftLink]
    let loader: ReadLoader
    /// The owner took one out.
    let remove: (DraftLink.ID) -> Void

    var body: some View {
        FlowRow(spacing: Space.related) {
            ForEach(links) { link in
                LinkChipFace(icon: link.thing.thingKind.icon) {
                    RecordTextView(RecordText(link.thing.title), role: .linkChip)
                    Button {
                        remove(link.id)
                    } label: {
                        IconView(.close, size: .size12)
                            .foregroundStyle(Palette.ink3)
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.press(.mark(radius: Radius.small)))
                    .accessibilityLabel(Text(verbatim: LinksWords.remove.text))
                    .help(Text(verbatim: LinksWords.remove.text))
                }
                // Whether it is kept on this Mac now.
                .holdingRead(Calls.linkFind, link.asked, in: loader)
            }
        }
    }
}

/// The things a sent message links, over it. A press opens one.
struct MessageLinks: View {
    let links: [MessageLink]
    let session: SessionId
    let context: ScreenContext

    var body: some View {
        let now = context.links(of: session)
        FlowRow(spacing: Space.related, packedTo: .trailing) {
            ForEach(Array(links.enumerated()), id: \.offset) { _, link in
                SentLinkChip(
                    chip: linkChip(link, now: now), kind: link.thingKind,
                    page: linkedPage(link.thingKind, link.id, in: session), context: context)
            }
        }
    }
}

/// The chip of one of them. One whose name can't be shown opens nothing.
private struct SentLinkChip: View {
    let chip: LinkChip
    let kind: LinkedKind
    let page: Route?
    let context: ScreenContext

    var body: some View {
        if case .named(let title, let newer) = chip, let page, context.opens(page) {
            Button {
                context.navigation.open(page)
            } label: {
                LinkChipFace(icon: kind.icon) {
                    RecordTextView(title, role: .linkChip)
                    if newer > 0 { Phrase(LinksWords.newer(newer), .linkChipDetail) }
                }
            }
            .buttonStyle(.press(.card(radius: LinkChipShape.radius)))
        } else {
            LinkChipFace(icon: kind.icon) { said }
        }
    }

    @ViewBuilder private var said: some View {
        switch chip {
        case .named(let title, _): RecordTextView(title, role: .linkChip)
        case .kind(let kind): Phrase(LinksWords.thing(kind), .linkChip)
        case .deleted(let kind): Phrase(LinksWords.deleted(kind), .linkChipDetail)
        }
    }
}

/// The look of a chip in a message: its icon, then what it says, on a quiet
/// ground. The skill picked for a message has the same.
struct LinkChipFace<Said: View>: View {
    let icon: Icon
    @ViewBuilder let said: Said

    var body: some View {
        HStack(spacing: Space.related) {
            IconView(icon, size: .size14).foregroundStyle(Palette.teal)
            said
        }
        .lineLimit(1)
        .padding(.horizontal, Space.blocks)
        // The row of chips gives each its own width up to this, and a longer
        // name ends in dots.
        .frame(maxWidth: 320, alignment: .leading)
        .frame(height: 30)
        .background(RoundedRectangle(cornerRadius: LinkChipShape.radius).fill(Palette.fill))
        .contentShape(RoundedRectangle(cornerRadius: LinkChipShape.radius))
    }
}

/// The corners of a chip.
private enum LinkChipShape {
    static let radius = Radius.control
}

/// Under a draft: which things kept on this Mac it sends to a paid model, and
/// whose that is. Nothing is drawn when it sends none.
struct SentOutLine: View {
    let line: JobsLine?

    var body: some View {
        if let line { JobsLineView(line, role: .notice).noteUnderTheDraft() }
    }
}

/// Under a draft, when one more was picked than a message can link.
struct LinksTooManyLine: View {
    let links: DraftLinks

    var body: some View {
        if links.tooMany { Phrase(LinksWords.tooMany, .notice).noteUnderTheDraft() }
    }
}

extension TextRole {
    /// The name on a chip of a linked thing. It is not kept at its full
    /// width, so a long one is cut where the chip ends.
    static let linkChip = TextRole(.small, Palette.ink)
    /// The quiet words after it.
    static let linkChipDetail = TextRole(.small, Palette.ink3, oneLine: true)
}
