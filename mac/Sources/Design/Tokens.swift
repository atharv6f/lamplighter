// The canvas's colours, radii, spaces and shadows, each named once. A view
// names one of these and never writes a colour, a radius, a space or a
// shadow of its own. The colours keep the names the canvas's generator gives
// them. A radius and a space are named by what they do, and a shadow by where
// the canvas puts it. The quiet colours have a deeper value for the Mac's
// Increase Contrast.

import AppKit
import SwiftUI

/// The canvas's colours.
///
/// They sit in a namespace of their own rather than on `Color`, because
/// SwiftUI already has a `Color.teal` and a `.fill` style, and a name here
/// that met one of those would quietly draw SwiftUI's colour instead.
public enum Palette {
    // The 22 colours the generator names.

    /// The page.
    public static let bg = rgb(0xFBFAF8)
    /// What stands on the page: a card, a field, a menu.
    public static let sheet = rgb(0xFFFFFF)
    /// The side menu.
    public static let side = rgb(sideValue)
    /// A soft area inside a page: a code box, a quiet band.
    public static let fill = rgb(0xF4F2EE)
    /// A row under the pointer.
    public static let hover = rgb(0xEFEDE9)
    /// The row of a side menu whose page is open.
    public static let picked = rgb(0xEAE8E3)
    /// A message the owner wrote.
    public static let bubble = rgb(0xEFEDE8)
    /// A card's border and a rule between rows.
    public static let line = rgb(Deepen.line)
    /// A rule inside a soft card.
    public static let line2 = rgb(Deepen.line2)
    /// A mark or a control that is at rest.
    public static let soft = rgb(Deepen.soft)
    /// The main text.
    public static let ink = rgb(0x2B2D2E)
    /// Text one step quieter.
    public static let ink2 = rgb(Deepen.ink2)
    /// Text two steps quieter. A little darker than the canvas's 0x6B6E70,
    /// which fell under 4.5 to 1 on a row that is open or under the pointer;
    /// the difference is hard to see, but every pair now passes.
    public static let ink3 = rgb(Deepen.ink3)
    /// What needs the owner, and nothing else.
    public static let amber = rgb(0xC08A35)
    /// The ground of a band or a card that needs the owner.
    public static let amberBg = rgb(0xF6F0E4)
    /// Text on that ground, and the words "Needs you".
    public static let amberInk = rgb(0x7A5A20)
    /// The app's own colour: the lamp, the one thing to do on a page, a link,
    /// running well and passed.
    public static let teal = rgb(0x3F6672)
    /// A failure.
    public static let fail = rgb(0xA24A2C)
    /// The ground of a band or a card about a failure.
    public static let failBg = rgb(0xF8EFEA)
    /// Text on that ground.
    public static let failInk = rgb(0x77452F)
    /// The ground of a line a change adds, as `failBg` is of one it
    /// removes.
    public static let addedBg = rgb(0xE9F1EC)
    /// The dark ground of a shown secret or of a message that wasn't sent.
    public static let night = rgb(0x1B1917)
    /// A raised part on the dark ground.
    public static let night2 = rgb(night2Value)
    /// A border on the dark ground.
    public static let nline = rgb(Deepen.nline)
    /// Text on the dark ground.
    public static let ntext = rgb(0xF3F0EA)
    /// Quieter text on the dark ground.
    public static let ntext2 = rgb(Deepen.ntext2)

    // The colours the generator writes inside single screens and pieces.

    /// Text and the knob on a control in the app's own colour.
    public static let white = rgb(0xFFFFFF)
    /// The border of a band about a failure, and of a control that throws
    /// something away.
    public static let failLine = rgb(Deepen.failLine)
    /// The halo round the dot of a step that is working.
    public static let workHalo = rgb(0x3F6672, opacity: 0.14)
    /// The halo round the dot of what is happening now in a chat or a job.
    public static let nowHalo = rgb(0x3F6672, opacity: 0.14)
    /// The ground of words marked in the message box.
    public static let markedWords = rgb(0x3F6672, opacity: 0.13)
    /// The light: the lamp's glass, and the lit part of an open page's icon.
    public static let light = rgb(0xF0A64B)
    /// The dot on the menu bar's lamp while something needs the owner. It has
    /// to be seen on a light menu bar and on a dark one.
    public static let menuBarDot = rgb(0xE8931F)

    /// Over the window while a sheet waits for an answer.
    public static let scrim = rgb(0x2B2D2E, opacity: 0.18)

    /// Every second row of a table in a reply.
    public static let rowTint = rgb(0xF7F5F2)
    /// Every second row of a table on the dark ground.
    public static let nrowTint = rgb(0x221F1C)

    // The grounds and the marks of the tiles accounts are drawn in, so each
    // is told from the others at a glance.

    /// The tile of something Lamplighter made or changed, whose mark is in the
    /// app's own colour.
    public static let ownTile = rgb(0xE8EFF0)
    /// A mail account's tile, and the mark on it.
    public static let mailTile = rgb(0xFBEAE4)
    /// The mark on that tile.
    public static let mailMark = rgb(0xA5402A)
    /// A calendar's tile.
    public static let calendarTile = rgb(0xE7EEF8)
    /// The mark on that tile.
    public static let calendarMark = rgb(0x2B5C9E)
    /// The tile of an account of messages.
    public static let messagesTile = rgb(0xF2E8F1)
    /// The mark on that tile.
    public static let messagesMark = rgb(0x6F3169)
    /// The tile under GitHub's mark, which is black.
    public static let githubTile = rgb(0xE8EAED)

    /// The grounds of the round stamps that tell one account from another,
    /// under a white letter.
    public static let stamps = [
        rgb(0x596B2F), rgb(0x7B5877), rgb(0x86581C), rgb(0x2F6B66), rgb(0x4C6E91), rgb(0x994A35),
    ]

    // The colours of code, by what each part is. Each reads at 4.5 to 1 or
    // more on a code block's ground: the first ones on the side's colour,
    // the night ones on night2.

    /// Words the language keeps for itself, such as `def` or `return`.
    public static let codeKeyword = rgb(0x8A3B8F)
    /// The name a function or a type is given where it is made.
    public static let codeTitle = rgb(0x1F5C99)
    /// A type or a name the language gives, such as `int`.
    public static let codeType = rgb(0x7A4E00)
    /// A string, and a line a change adds.
    public static let codeString = rgb(0x2F6B2F)
    /// A number.
    public static let codeNumber = rgb(0x9A4A00)
    /// A line a change removes.
    public static let codeRemoved = rgb(0xAD4827)
    /// Words the language keeps for itself, on the dark ground.
    public static let ncodeKeyword = rgb(0xD7A1DA)
    /// A name where it is made, on the dark ground.
    public static let ncodeTitle = rgb(0x93BDEB)
    /// A type, on the dark ground.
    public static let ncodeType = rgb(0xDDB868)
    /// A string, and a line a change adds, on the dark ground.
    public static let ncodeString = rgb(0x9FCC92)
    /// A number, on the dark ground.
    public static let ncodeNumber = rgb(0xEFA772)
    /// A line a change removes, on the dark ground.
    public static let ncodeRemoved = rgb(0xF09A80)

    // The ground of a code block, written for a web page: the page a
    // diagram is drawn in takes the ground of the block it is shown in.

    /// A code block's ground, the side's colour, for a web page.
    public static let pageSide = css(sideValue)
    /// A code block's dark ground, for a web page.
    public static let pageNight2 = css(night2Value)

    private static let sideValue: UInt32 = 0xF5F4F1
    private static let night2Value: UInt32 = 0x272420

    /// A colour written as a web page writes it: `#` and six hex digits.
    static func css(_ hex: UInt32) -> String {
        let digits = String(hex, radix: 16, uppercase: true)
        return "#" + String(repeating: "0", count: 6 - digits.count) + digits
    }

    // A colour the Mac gives, not the canvas.

    /// The ring round the field the keyboard is in: the Mac's own focus
    /// colour, which follows the owner's accent colour in System Settings.
    public static let focusRing = Color(nsColor: .keyboardFocusIndicatorColor)

    /// A colour from its sRGB value written as six hex digits, as the
    /// canvas writes it.
    static func rgb(_ hex: UInt32, opacity: Double = 1) -> Color {
        Color(
            .sRGB,
            red: Double((hex >> 16) & 0xFF) / 255,
            green: Double((hex >> 8) & 0xFF) / 255,
            blue: Double(hex & 0xFF) / 255,
            opacity: opacity
        )
    }

    /// A colour that is deeper while the Mac's Increase Contrast is on:
    /// quiet text darker, and rules and borders strong enough to see.
    /// AppKit then draws the app's light appearance in its higher-contrast
    /// form, and this picks the deeper value for it.
    static func rgb(_ colour: Deepened) -> Color {
        Color(
            nsColor: NSColor(name: nil) { appearance in
                let match = appearance.bestMatch(from: [.aqua, .accessibilityHighContrastAqua])
                return NSColor(rgb(colour.value(in: match)))
            })
    }

    /// A colour of the canvas as AppKit's own kind of colour, for the two
    /// text views drawn with AppKit: the composer's field and the text that
    /// can be selected.
    static func forAppKit(_ colour: Color) -> NSColor {
        NSColor(colour)
    }
}

/// A colour of the canvas and the deeper value it takes while the Mac's
/// Increase Contrast is on.
struct Deepened: Sendable {
    let canvas: UInt32
    let deeper: UInt32

    /// The value to draw in the appearance AppKit matched: the deeper one in
    /// the light appearance's higher-contrast form.
    func value(in match: NSAppearance.Name?) -> UInt32 {
        match == .accessibilityHighContrastAqua ? deeper : canvas
    }
}

/// The colours that Increase Contrast deepens, by the names they have in
/// `Palette`.
enum Deepen {
    static let line = Deepened(canvas: 0xEFEDE8, deeper: 0x948E85)
    static let line2 = Deepened(canvas: 0xE6E3DD, deeper: 0x8E887F)
    static let soft = Deepened(canvas: 0xD9D7D2, deeper: 0x7F7970)
    static let ink2 = Deepened(canvas: 0x46494B, deeper: 0x2E3032)
    static let ink3 = Deepened(canvas: 0x63686B, deeper: 0x46494B)
    static let nline = Deepened(canvas: 0x3B3731, deeper: 0x77716A)
    static let ntext2 = Deepened(canvas: 0xB8B2A8, deeper: 0xE2DDD5)
    static let failLine = Deepened(canvas: 0xE9C3B6, deeper: 0xC07A63)
}

/// The corner radii, in points: four sizes, the bigger the thing, the bigger
/// its corner, so small differences between pages cannot read as untidy.
///
/// A round mark is a `Circle` and a pill is a `Capsule`, so neither has a
/// radius here.
public enum Radius {
    /// The shape of a mark itself, not a box's corner: the square of a
    /// failure, the square in a stop control.
    public static let mark: CGFloat = 2
    /// Inline code, a small chip, a control with only an icon, a menu's row.
    public static let small: CGFloat = 6
    /// A button, a field, a code block.
    public static let control: CGFloat = 10
    /// A card, a menu, a list.
    public static let card: CGFloat = 14
    /// A message the owner wrote, and the composer.
    public static let large: CGFloat = 20
}

/// The space between and inside things, in points: seven numbers, so the
/// eye sees what belongs together. A space is named by the job it most often
/// does, and a view picks the nearest job.
public enum Space {
    /// Inside a control, and between lines that belong together.
    public static let inControl: CGFloat = 4
    /// Between related things: an icon and its words, a row's parts.
    public static let related: CGFloat = 8
    /// Between the blocks of a reply, and between rows.
    public static let blocks: CGFloat = 12
    /// Inside a card or a field's box.
    public static let inCard: CGFloat = 16
    /// Between cards.
    public static let cards: CGFloat = 24
    /// Between the parts of a page.
    public static let parts: CGFloat = 32
    /// Between the biggest parts of a page, and round the page itself.
    public static let page: CGFloat = 48
}

/// The colours of the street at night that the set-up is drawn on, and of the
/// words and the buttons over it. They are the street's alone, so they are not
/// among the app's own.
public enum StreetPalette {
    /// The sky, from the top down to the roofs.
    public static let sky = Gradient(stops: [
        .init(color: Palette.rgb(0x1B323C), location: 0),
        .init(color: Palette.rgb(0x2F5561), location: 0.42),
        .init(color: Palette.rgb(0x7F7F83), location: 0.68),
        .init(color: Palette.rgb(0xD89C78), location: 0.88),
    ])
    /// A star.
    public static let star = Palette.rgb(0xFFFFFF, opacity: 0.6)
    /// The houses far behind.
    public static let farHouse = Palette.rgb(0x4A6670, opacity: 0.55)
    /// The houses of the street.
    public static let house = Palette.rgb(0x182B33)
    /// A window with no light in it.
    public static let window = Palette.rgb(0x22383F)
    /// The light of the lamps and of a window, and the one thing to press.
    public static let light = Palette.rgb(0xFFD48A)
    /// The ground, and a button that is not the one thing to press.
    public static let ground = Palette.rgb(0x101F26)
    /// The kerb.
    public static let kerb = Palette.rgb(0x2B444D)
    /// A lamp's post and its frame.
    public static let ironwork = Palette.rgb(0x0B161B)
    /// The glass of a lamp that is not lit.
    public static let pane = Palette.rgb(0x29424C)
    /// The glow round a flame, from the middle out.
    public static let glow = Gradient(stops: [
        .init(color: Palette.rgb(0xFFE3AE, opacity: 0.95), location: 0),
        .init(color: Palette.rgb(0xFFD48A, opacity: 0.5), location: 0.25),
        .init(color: Palette.rgb(0xFFC670, opacity: 0), location: 1),
    ])
    /// The light of a lamp on the ground.
    public static let pool = Palette.rgb(0xFFD48A, opacity: 0.26)
    /// The cat.
    public static let cat = Palette.rgb(0x0D1A20)
    /// The man's coat, from its dark sleeve to its lit front.
    public static let sleeve = Palette.rgb(0x8D3D31)
    /// The coat itself.
    public static let coat = Palette.rgb(0xA5493A)
    /// The coat's front.
    public static let coatFront = Palette.rgb(0xC4614C)
    /// His scarf.
    public static let scarf = Palette.rgb(0xE9B765)
    /// His face and his hand.
    public static let face = Palette.rgb(0xEBC7A3)
    /// His hat.
    public static let hat = Palette.rgb(0x1D3640)
    /// The pole he lights the lamps with.
    public static let pole = Palette.rgb(0xC9A676)
    /// His front leg. The other is in the ironwork's colour.
    public static let frontLeg = Palette.rgb(0x152A33)

    /// What he says is written on this.
    public static let speech = Palette.rgb(0xFBF6EA)
    /// The words he says, and the words on a sign.
    public static let ink = Palette.rgb(0x23292B)
    /// The quieter words under them.
    public static let ink2 = Palette.rgb(0x535A5C)
    /// Words on the button that is the one thing to press.
    public static let onLight = Palette.rgb(0x2B2418)
    /// A sign on a house.
    public static let sign = Palette.rgb(0xDDE3DF)
    /// A line of words straight on the street.
    public static let onStreet = Palette.rgb(0xE1E8E6)
    /// What was found in a house, straight on its wall.
    public static let onHouse = Palette.rgb(0xC3CFCF)

    /// The dark over the page the tour shows.
    public static let tourDark = Palette.rgb(0x12242C, opacity: 0.86)
    /// How the dark is taken away over what the tour shows, from the middle out.
    public static let tourHole = Gradient(stops: [
        .init(color: Palette.rgb(0x000000), location: 0),
        .init(color: Palette.rgb(0x000000), location: 0.68),
        .init(color: Palette.rgb(0x000000, opacity: 0), location: 1),
    ])
    /// The warm light round what the tour shows, from the middle out.
    public static let tourLight = Gradient(stops: [
        .init(color: Palette.rgb(0xFFD48A, opacity: 0.08), location: 0),
        .init(color: Palette.rgb(0xFFD48A, opacity: 0.22), location: 0.68),
        .init(color: Palette.rgb(0xFFD48A, opacity: 0), location: 1),
    ])
}

/// The spaces and the corners of the set-up's own large words and buttons,
/// which are drawn bigger than the app's pages.
public enum StreetSpace {
    /// Between the buttons in a column.
    public static let buttons: CGFloat = 10
    /// Beside the words of a button.
    public static let inButton: CGFloat = 28
    /// Beside the words of the one thing to press.
    public static let inMainButton: CGFloat = 38
    /// A button's corner.
    public static let button: CGFloat = 17
    /// Beside what he says.
    public static let speechSide: CGFloat = 30
    /// Over and under what he says.
    public static let speechEdge: CGFloat = 26
    /// Beside the tail of what he says, up to the first button.
    public static let besideTail: CGFloat = 70
    /// Under what he says in the tour, where his head is at the tail's foot.
    public static let overHead: CGFloat = 144
    /// The corner of what he says.
    public static let speech: CGFloat = 28
    /// The corner of a sign on a house.
    public static let sign: CGFloat = 9
    /// The corner of a sign that is pressed.
    public static let pressedSign: CGFloat = 12
}

/// A shadow, in the canvas's own terms: its colour, its blur and how far it
/// falls, in points.
public struct Shadow: Sendable, Equatable {
    /// The shadow's colour.
    public let color: Color
    /// The blur, as the canvas writes it.
    public let blur: CGFloat
    /// How far it falls to the right.
    public let x: CGFloat
    /// How far it falls down.
    public let y: CGFloat

    /// Under a card that stands on the page: an ask card, the composer, a
    /// card of the settings.
    public static let card = Shadow(
        color: Palette.rgb(0x2B2D2E, opacity: 0.06), blur: 14, x: 0, y: 2)
    /// Under the card that is picked in a list of cards.
    public static let picked = Shadow(
        color: Palette.rgb(0x2B2D2E, opacity: 0.08), blur: 10, x: 0, y: 2)
    /// Under a menu, which stands over the page.
    public static let menu = Shadow(
        color: Palette.rgb(0x2B2D2E, opacity: 0.14), blur: 36, x: 0, y: 10)
    /// At the left of a side panel that slides over the page.
    public static let drawer = Shadow(
        color: Palette.rgb(0x2B2D2E, opacity: 0.08), blur: 40, x: -18, y: 0)
}

extension View {
    /// Draws the canvas's shadow under this view.
    ///
    /// The canvas's blur is the CSS one, whose blur is twice the spread of
    /// the shadow's fall-off. SwiftUI's radius is that spread, so it is half
    /// the canvas's number.
    public func dropShadow(_ shadow: Shadow) -> some View {
        self.shadow(color: shadow.color, radius: shadow.blur / 2, x: shadow.x, y: shadow.y)
    }
}
