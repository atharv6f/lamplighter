"""What a model is told of how to write slides, and of what is wrong with them."""

from lamplighter.ports import SlideFault

HOW_TO = """\
Write one <style>, then one <section> for each slide, and nothing else. A slide is
1920 by 1080 pixels. Give each slide the layout that suits what it says, and no two
the same one.

The colors and letters come from the artifact's look, as these variables: --page
(behind everything), --text, --quiet (less important text), --accent,
--heading-font, --text-font, --corners (round corners). Use them instead of colors
and font names of your own. Set further variables on :root where you need them, such
as one for text on the accent color. Everything already has --page behind it, --text
as its color and the right font; headings and paragraphs have no margin.

- Inside a section use only h1, h2, h3, p, b, i, span, ul, ol, li, div, table, tr,
  th, td, and for a chart <x-chart type="line" data="Aug,1200;Sep,1900"></x-chart>,
  where type is line or bar. Give a chart a height and a font-size. Its color is
  --accent.
- Lay out with flex, grid or absolute positions. Keep 120 pixels free at every edge,
  apart from blocks of color.
- No text under 28 pixels. Text must not run over other text, out of its block or
  off the slide. Say less when it doesn't fit.
- No pictures, scripts, links or @ rules, nothing drawn with ::before or ::after,
  and nothing turned or stretched with rotate or scale.
- What you want to say and not show goes in one <aside> at the end of the section:
  those are the speaker's notes.
- Only say what you were told or have read. Make up no number, name or claim.

Example of a slide:
<style>
:root { --on-accent: #ffffff; }
.split { display: grid; grid-template-columns: 1fr 520px; gap: 100px;
  padding: 120px; align-items: center; }
.split h1 { font-size: 110px; line-height: 1.05; }
.split p { font-size: 36px; color: var(--quiet); margin-top: 40px; }
.split .big { background: var(--accent); color: var(--on-accent);
  border-radius: var(--corners); padding: 60px; font-size: 150px; }
</style>
<section class="split">
  <div><h1>Bread sells out by noon</h1><p>On 9 of 10 Saturdays</p></div>
  <p class="big">9/10</p>
  <aside>Ask who has come too late before.</aside>
</section>"""


def told(fault: SlideFault) -> str:
    """Say what is wrong with a box as it is shown, and what to do about it."""
    box = f'{fault.part_id}, "{fault.words}"'
    match fault.kind:
        case "off_slide":
            return f"{box}: runs off the slide. Make it smaller, or say less."
        case "cut_off":
            return f"{box}: runs out of its block. Give it more room, or say less."
        case "overlap":
            return f'{box}: lies on "{fault.behind}". Move them apart.'
        case "covered":
            return f"{box}: lies under something that hides it. Move one of them."
        case "small":
            return f"{box}: is too small to read from a chair. Use 28 pixels or more."
        case "unreadable":
            # A company color once turned brown because the text on it was at
            # fault, so the sentence says which of the two may change.
            return (
                f"{box}: the text is {fault.color} on {fault.behind}, a contrast of "
                f"{fault.contrast:g}, and it needs {fault.needs:g}. Change the color "
                f"of the text, not {fault.behind}."
            )
