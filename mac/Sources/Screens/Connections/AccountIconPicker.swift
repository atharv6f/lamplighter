// The mark at an account's title, which opens the pictures and the colours the
// owner can pick for it. What they pick shows at once, so the menu stays open
// for a colour after a picture, or for another try.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The account's mark, pressed to change it.
struct AccountIconButton: View {
    let head: AccountHead
    let acts: ConnectorActs
    let mayChange: Bool
    @State private var isOpen: Bool

    /// The button, with its menu open at first in a picture.
    init(head: AccountHead, acts: ConnectorActs, mayChange: Bool, isOpen: Bool = false) {
        self.head = head
        self.acts = acts
        self.mayChange = mayChange
        _isOpen = State(initialValue: isOpen)
    }

    var body: some View {
        Button {
            isOpen.toggle()
        } label: {
            AccountStampView(head.stamp, size: .title)
        }
        .buttonStyle(.press(.mark(radius: AccountStampView.Size.title.rawValue / 2)))
        .accessibilityLabel(Text(verbatim: AccountWords.changeIcon.text))
        .help(AccountWords.changeIcon.text)
        .disabled(!mayChange)
        // A menu opens 40 points under the top of its control, and the mark is
        // taller than that.
        .background(alignment: .bottom) {
            Color.clear
                .frame(height: 32)
                .menuOverPage(isOpen: isOpen && mayChange, edge: .leading) {
                    PageMenu(width: .fitted, close: { isOpen = false }) {
                        AccountIconPicker(stamp: head.stamp, acts: acts)
                    }
                }
        }
    }
}

/// The pictures, and under them the colours and the way back to the letter.
private struct AccountIconPicker: View {
    let stamp: AccountStamp
    let acts: ConnectorActs

    private static let across = 6
    private static let cell: CGFloat = 44

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            LazyVGrid(
                columns: Array(
                    repeating: GridItem(.fixed(Self.cell), spacing: Space.inControl),
                    count: Self.across),
                spacing: Space.inControl
            ) {
                ForEach(AccountStamp.symbols, id: \.self) { symbol(for: $0) }
            }
            .fixedSize()
            HStack(spacing: Space.related) {
                ForEach(AccountStamp.colours, id: \.self) { swatch(of: $0) }
                Spacer(minLength: Space.blocks)
                Button {
                    pick(.letter)
                } label: {
                    Text(verbatim: AccountWords.useLetter.text)
                }
                .buttonStyle(.canvas(.line, height: .small))
                .disabled(stamp.symbol == nil)
                .menuChoice { pick(.letter) }
            }
        }
        .padding(Space.related)
        .disabled(acts.isBusy)
    }

    private func symbol(for symbol: AccountSymbol) -> some View {
        let isPicked = stamp.symbol == symbol
        return Button {
            pick(symbol)
        } label: {
            if let icon = accountIcon(symbol) {
                IconView(icon, size: .size18)
                    .foregroundStyle(Palette.ink)
                    .frame(width: Self.cell, height: Self.cell)
                    .background(
                        RoundedRectangle(cornerRadius: Radius.control)
                            .fill(isPicked ? Palette.picked : .clear)
                    )
                    .overlay(
                        RoundedRectangle(cornerRadius: Radius.control)
                            .strokeBorder(Palette.teal, lineWidth: isPicked ? 2 : 0)
                    )
                    .contentShape(Rectangle())
            }
        }
        .buttonStyle(.press(.mark(radius: Radius.control)))
        .menuChoice { pick(symbol) }
        .accessibilityLabel(Text(verbatim: AccountWords.symbols[symbol]?.text ?? ""))
        .accessibilityAddTraits(isPicked ? .isSelected : [])
    }

    private func swatch(of colour: AccountColour) -> some View {
        let isPicked = stamp.colour == colour
        return Button {
            Task { await acts.mark(in: colour) }
        } label: {
            Circle()
                .fill(accountGround(colour))
                .frame(width: 20, height: 20)
                .padding(Space.inControl)
                .overlay(Circle().strokeBorder(Palette.ink, lineWidth: isPicked ? 2 : 0))
                .contentShape(Circle())
        }
        .buttonStyle(.press(.mark(radius: 14)))
        .menuChoice { Task { await acts.mark(in: colour) } }
        .accessibilityLabel(Text(verbatim: AccountWords.colours[colour]?.text ?? ""))
        .accessibilityAddTraits(isPicked ? .isSelected : [])
    }

    private func pick(_ symbol: AccountSymbol) {
        Task { await acts.mark(with: symbol) }
    }
}

/// The app's icon for a picture an account can have.
func accountIcon(_ symbol: AccountSymbol) -> Icon? {
    symbolIcons[symbol]
}

/// The ground of a mark in this colour.
func accountGround(_ colour: AccountColour) -> Color {
    Palette.stamps[AccountStamp.colours.firstIndex(of: colour) ?? 0]
}

private let symbolIcons: [AccountSymbol: Icon] = [
    .briefcase: .briefcase, .house: .house, .buildings: .buildings, .school: .school,
    .person: .person, .people: .people, .heart: .heart, .bank: .bank, .bag: .bag,
    .plane: .plane, .code: .code, .flask: .flask, .book: .book, .palette: .palette,
    .music: .music, .camera: .camera, .wrench: .wrench, .leaf: .leaf, .star: .star,
    .flag: .flag, .shield: .shield, .bolt: .bolt, .globe: .web, .lamp: .lamp,
]
