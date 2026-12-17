// The bodies areas plug into the ask card, one per field a question may
// carry: a push's change, a job, a skill. A page that draws a question makes
// its bodies here, hands their parts to the core's card, and hands their
// views to the card's view, which draws them in the box under the tool and
// its arguments. A body is made only for a field the question carries, and
// only where the gate let its part line in on the page.

import Core
import LinkRecords
import SwiftUI

/// The body one area plugs into the ask card for one field.
struct CardBodyLine {
    /// The part line the gate reads, of the kind `cardBody`.
    let line: PartLine
    /// The field it draws.
    let field: CardField
    /// Makes the body for a question, reading through the client of the
    /// screen's source and drawing times in the screen's zone.
    let make: @MainActor (Question, ScreenContext) -> CardBody
}

/// One question's body for one field: the core's part, which says when the
/// yes may be pressed, and the view that draws it.
struct CardBody {
    let part: any CardPart
    let view: AnyView
}

/// The bodies of a question's fields, made for its card, from the lines the
/// gate let in on the page. A field with no body plugged in is left to the
/// card, which says it cannot show all of the question.
///
/// A page makes the bodies once, with the card, and keeps them beside it for
/// as long as it keeps the card: a body holds what was read whole, so bodies
/// made again on each drawing would forget it and turn the yes off again.
@MainActor func cardBodies(
    for question: Question, context: ScreenContext, plugged: [PartLine],
    lines: [CardBodyLine] = ShellLines.cardBodies
) -> [CardField: CardBody] {
    var bodies: [CardField: CardBody] = [:]
    for line in lines
    where plugged.contains(line.line) && question.cardFields.contains(line.field)
        && bodies[line.field] == nil
    {
        bodies[line.field] = line.make(question, context)
    }
    return bodies
}
