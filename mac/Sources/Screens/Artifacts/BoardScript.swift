// The app's own script in a whiteboard's page: it moves a box under the
// mouse and says where it was let go, and puts a new drawing in place.

/// The app's own script for a whiteboard.
enum BoardScript {
    static let name = "whiteboard"

    /// While a box moves, its arrows are plain lines to it. The app draws
    /// them properly once the box is let go. The page is the app's own
    /// drawing with every word escaped, so each element found is the app's.
    static let source = """
        // The box that is held: its elements, where its middle was, and where
        // the mouse took it.
        let held = null
        // A drawing that came meanwhile. In place at once, it would take the
        // box out of the hand.
        let waiting = null

        const board = () => document.getElementById('board')
        // How far a box was dragged since it was drawn.
        const shiftOf = box => {
            const matrix = box.transform.baseVal.consolidate()?.matrix
            return {x: matrix?.e ?? 0, y: matrix?.f ?? 0}
        }
        const rectOf = box => {
            const rect = box.querySelector('rect')
            const [x, y, width, height] =
                ['x', 'y', 'width', 'height'].map(name => Number(rect.getAttribute(name)))
            const shift = shiftOf(box)
            return {x: x + shift.x + width / 2, y: y + shift.y + height / 2, width, height}
        }
        const boxOf = key => [...board().querySelectorAll('.box')].find(
            box => box.dataset.key === key)
        // The mouse in the drawing's own measure, whatever its size on screen.
        const at = event => new DOMPoint(event.clientX, event.clientY)
            .matrixTransform(board().getScreenCTM().inverse())

        // Where the line from the middle of a box to a point leaves the box.
        const edge = (box, to) => {
            const [x, y] = [to.x - box.x, to.y - box.y]
            const share = Math.min(
                box.width / 2 / Math.max(Math.abs(x), 0.01),
                box.height / 2 / Math.max(Math.abs(y), 0.01), 1)
            return `${box.x + x * share} ${box.y + y * share}`
        }

        const grab = (box, event) => {
            const key = box.dataset.key
            const nears = [...board().querySelectorAll('.near')]
            const arrows = [...board().querySelectorAll('.arrow')]
                .filter(arrow => [arrow.dataset.from, arrow.dataset.to].includes(key))
                .map(arrow => {
                    const isFrom = arrow.dataset.from === key
                    const other = boxOf(isFrom ? arrow.dataset.to : arrow.dataset.from)
                    const near = nears.find(each => each.dataset.part === arrow.dataset.part)
                    return {lines: [arrow.querySelector('path'), near], arrow, isFrom, other: rectOf(other)}
                })
            held = {
                box, arrows, rect: rectOf(box), shift: shiftOf(box), from: at(event), by: null,
                press: {x: event.clientX, y: event.clientY},
            }
        }

        const move = event => {
            const now = at(event)
            const [x, y] = [now.x - held.from.x, now.y - held.from.y]
            // A press that shakes a little is not a drag. It is one for the
            // comments, which measure it the same way.
            const {press} = held
            if (!held.by && Math.hypot(event.clientX - press.x, event.clientY - press.y) <= 4) return
            // Drawn last, so it passes over the others.
            if (!held.by) held.box.parentNode.append(held.box)
            held.by = {x, y}
            const rect = {...held.rect, x: held.rect.x + x, y: held.rect.y + y}
            held.box.setAttribute('transform', `translate(${held.shift.x + x} ${held.shift.y + y})`)
            for (const {lines, arrow, isFrom, other} of held.arrows) {
                const [start, end] = isFrom ? [rect, other] : [other, rect]
                const line = `M${edge(start, end)}L${edge(end, start)}`
                for (const path of lines) path?.setAttribute('d', line)
                for (const words of arrow.querySelectorAll('rect, text')) words.remove()
            }
        }

        const letGo = () => {
            const {box, by} = held
            const text = waiting
            held = waiting = null
            // The app answers a drag with a drawing of its own.
            if (by) say(JSON.stringify({moved: box.dataset.part, ...by}))
            else if (text) put(text)
        }

        const put = text => {
            const drawn = new DOMParser().parseFromString(text, 'text/html')
            document.querySelector('style').replaceWith(drawn.querySelector('style'))
            document.querySelector('main').replaceWith(drawn.querySelector('main'))
        }

        addEventListener('mousedown', event => {
            if (!event.isTrusted || event.button !== 0 || held) return
            const box = event.target.closest('.movable .box')
            if (!box) return
            // Or the words the mouse passes would be selected.
            event.preventDefault()
            grab(box, event)
        }, true)
        addEventListener('mousemove', event => {
            if (!event.isTrusted || !held) return
            // The button was let go where the page couldn't see it.
            // `which` is the button this event itself tells of. `buttons` is what
            // the mouse holds by now, which may be later than the event.
            if (event.which === 1) move(event); else letGo()
        }, true)
        addEventListener('mouseup', event => {
            if (event.isTrusted && event.button === 0 && held) letGo()
        }, true)
        addEventListener('keydown', event => {
            if (!event.isTrusted || event.key !== 'Escape' || !held) return
            held = waiting = null
            say('{}')
        }, true)

        return {
            // Puts another drawing in place, and keeps where the page is
            // scrolled to. The text is the app's own, with every word of the
            // board escaped, as the page's first text was.
            draw: text => {
                if (held) waiting = text; else put(text)
            },
        }
        """
}
