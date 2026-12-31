// The app's own script for changing slides by hand: a press chooses a thing
// on the slide, a drag moves it or gives it another size, and its words can be
// typed in. The script tells the app what to save. It counts on the script
// that shows the slides, and calls the one for comments.

/// The script for changing slides by hand.
enum SlidesScript {
    static let name = "slides"

    /// The script. It acts only on real presses and keys. The app calls:
    /// - `fill` with a version of the slides, as `SlidesFill` writes it.
    /// - `answered` with what came of the oldest change that was told of.
    static let source = #"""
        const WIDTH = 1920, HEIGHT = 1080, HIGHEST = 999
        const LEAST = { width: 60, height: 30 }
        const COLORS = ['text', 'quiet', 'accent', 'page']
        const CORNERS = ['nw', 'ne', 'sw', 'se']
        const parts = () => lamplighter.stage.parts()

        // What the page shows, a version that waits to be shown, the changes that
        // have no answer yet, and the version that holds those that have one.
        let shown = null, held = null, needs = 0, sent = 0
        const open = new Set()
        // The thing that is chosen, the one in the hand, and the box typed in.
        let chosen = null, hand = null, typed = null
        // The slide a new one was asked for after.
        let addedAfter = null
        let tools = null, bar = null, menu = null, plus = null, note = null

        // Every measure is in the slide's own pixels, whatever its size here.
        const scale = () => parts().frame.getBoundingClientRect().width / WIDTH
        const spot = (x, y) => {
          const from = parts().frame.getBoundingClientRect(), by = scale()
          return { x: (x - from.left) / by, y: (y - from.top) / by }
        }
        const rectOf = element => {
          const box = element.getBoundingClientRect(), { x, y } = spot(box.left, box.top)
          return { left: x, top: y, width: box.width / scale(), height: box.height / scale() }
        }

        // A card is a block with a color or an edge that holds boxes. One as wide or
        // as high as the slide is the ground they stand on, and stays.
        // So does one that things on it are placed past, since a move would take them
        // along twice.
        const isCard = element => {
          if (element.dataset.part || !element.querySelector('[data-part]')) return false
          const style = getComputedStyle(element), box = rectOf(element)
          const hasEdge = ['Top', 'Right', 'Bottom', 'Left'].some(
            side => parseFloat(style[`border${side}Width`]) > 0)
          const isClear = /^transparent$|[,/] ?0\)$/.test(style.backgroundColor)
          const isDrawn = hasEdge || !isClear || style.backgroundImage !== 'none'
            || style.boxShadow !== 'none'
          return isDrawn && box.width < WIDTH - 4 && box.height < HEIGHT - 4 && holdsAll(element, style)
        }
        const holdsAll = (element, style) => style.position !== 'static' || style.translate !== 'none'
          || [...element.querySelectorAll('*')].every(each =>
            getComputedStyle(each).position !== 'absolute' || element.contains(each.offsetParent))
        const isBox = element => Boolean(element.dataset.part)
        // The things under a press, from the outermost card in to the box.
        const thingsAt = path => {
          const { slide } = parts(), end = path.indexOf(slide)
          const under = path.slice(0, Math.max(end, 0)).filter(each => each instanceof Element)
          return under.filter(each => isBox(each) || isCard(each)).reverse()
        }
        const others = element => [...parts().slide.querySelectorAll('*')].filter(
          each => (isBox(each) || isCard(each)) && !each.contains(element) && !element.contains(each))

        // What the service calls a thing: a box by its id, a card by a box in it and
        // how far up from there it is.
        const nameOf = element => {
          if (isBox(element)) return { part: element.dataset.part, up: 0, holds: [] }
          const boxes = [...element.querySelectorAll('[data-part]')]
          let up = 0
          for (let each = boxes[0]; each !== element; each = each.parentElement) up++
          return { part: boxes[0].dataset.part, up, holds: boxes.map(box => box.dataset.part) }
        }
        const find = ({ part, up }) => {
          const { slide } = parts()
          let element = slide.querySelector(`[data-part="${CSS.escape(part)}"]`)
          for (let left = up; element && left; left--) element = element.parentElement
          return element && element !== slide && slide.contains(element) ? element : null
        }

        // Each change says which version it was made on.
        const tell = change => say(JSON.stringify({ version: shown.version, ...change }))
        const send = change => {
          // A page loaded anew counts from 1 again, and gets no answer of this one.
          const id = `${performance.timeOrigin} ${++sent}`
          open.add(id)
          clearNote()
          tell({ ...change, id })
        }
        const sendStyle = style => send({ change: 'arrange', ...nameOf(chosen), style })
        const give = style => {
          for (const [name, value] of Object.entries(style)) chosen.style.setProperty(name, value)
        }

        const make = (name, attributes = {}, text = '') => {
          const element = document.createElement(name)
          for (const [key, value] of Object.entries(attributes)) element.setAttribute(key, value)
          element.textContent = text
          return element
        }
        const px = number => `${Math.round(number)}px`
        const put = (element, left, top, more = {}) =>
          Object.assign(element.style, { left: px(left), top: px(top), ...more })

        const choose = element => {
          chosen = element
          menu.hidden = true
          clearNote()
          place()
        }
        // Puts the frame, its corners and the bar where the chosen thing is.
        const place = () => {
          tools.hidden = !chosen
          if (!chosen) return
          const from = parts().stage.getBoundingClientRect(), box = chosen.getBoundingClientRect()
          const [left, top] = [box.left - from.left, box.top - from.top]
          // Round words that are typed, it stands a little off them.
          const off = typed ? 5 : 0
          put(tools.querySelector('.round'), left - off, top - off,
            { width: px(box.width + 2 * off), height: px(box.height + 2 * off) })
          for (const corner of tools.querySelectorAll('[data-corner]')) {
            const [down, right] = [corner.dataset.corner[0] === 's', corner.dataset.corner[1] === 'e']
            put(corner, left + (right ? box.width : 0), top + (down ? box.height : 0))
            corner.hidden = Boolean(typed)
          }
          // It would lie over what is typed or dragged.
          bar.hidden = Boolean(typed || hand?.moved)
          if (bar.hidden) return
          bar.querySelector('[data-do=type]').hidden = !textIn(chosen)
          const room = innerWidth - bar.offsetWidth - 8
          const over = box.top - bar.offsetHeight - 12
          put(bar, Math.max(8, Math.min(box.left, room)) - from.left,
            (over < 8 ? Math.min(box.bottom + 12, innerHeight - bar.offsetHeight - 8) : over) - from.top)
        }
        const guide = (x, y) => {
          const { stage, frame } = parts(), by = scale()
          const from = stage.getBoundingClientRect(), slide = frame.getBoundingClientRect()
          const [across, down] = tools.querySelectorAll('.line')
          across.hidden = x === null
          down.hidden = y === null
          if (x !== null) put(across, slide.left - from.left + x * by, slide.top - from.top - 14,
            { height: px(slide.height + 28) })
          if (y !== null) put(down, slide.left - from.left - 14, slide.top - from.top + y * by,
            { width: px(slide.width + 28) })
        }

        // How far a thing was moved before. A share of its size is one as well.
        const shiftOf = (style, box) => {
          if (style.translate === 'none') return { x: 0, y: 0 }
          const [x, y = '0'] = style.translate.split(' ')
          const size = (text, whole) => parseFloat(text) * (text.endsWith('%') ? whole / 100 : 1)
          return { x: size(x, box.width), y: size(y, box.height) }
        }
        const grab = (event, corner, next) => {
          const style = getComputedStyle(chosen), box = rectOf(chosen)
          const lines = { x: [WIDTH / 2], y: [HEIGHT / 2] }
          const beside = others(chosen).map(other => ({ element: other, was: rectOf(other) }))
          for (const { was: other } of beside) {
            lines.x.push(other.left, other.left + other.width / 2, other.left + other.width)
            lines.y.push(other.top, other.top + other.height / 2, other.top + other.height)
          }
          hand = {
            corner, next, box, lines, beside, from: spot(event.clientX, event.clientY), moved: false,
            before: chosen.getAttribute('style'), style: {}, shift: shiftOf(style, box),
            right: parseFloat(style.marginRight) || 0, bottom: parseFloat(style.marginBottom) || 0,
            // A word in a line of words can't be moved by itself.
            more: style.display === 'inline' ? { display: 'inline-block' } : {},
          }
        }
        const lay = style => {
          Object.assign(hand.style, style)
          give(style)
        }
        // How far to move so that one of these edges lies on a line of another thing.
        const snapped = (edges, lines) => {
          let best = { by: 0, line: null }, reach = 6 / scale()
          for (const line of lines) for (const edge of edges) {
            if (Math.abs(line - edge) >= reach) continue
            reach = Math.abs(line - edge)
            best = { by: line - edge, line }
          }
          return best
        }
        const between = (value, one, other) =>
          Math.min(Math.max(value, Math.min(one, other)), Math.max(one, other))
        const move = event => {
          const now = spot(event.clientX, event.clientY)
          const x = now.x - hand.from.x, y = now.y - hand.from.y
          // A press that shakes a little is not a drag.
          if (!hand.moved && Math.hypot(x, y) * scale() < 4) return
          if (!hand.moved) lay(hand.more)
          hand.moved = true
          if (hand.corner) size(x, y)
          else shift(x, y)
          place()
        }
        const translate = (x, y) => lay({ translate: `${px(x)} ${px(y)}` })
        const shift = (x, y) => {
          const { box, lines } = hand
          // It stays on the slide, or as far on it as it was.
          const left = between(box.left + x, Math.min(0, box.left), Math.max(WIDTH - box.width, box.left))
          const top = between(box.top + y, Math.min(0, box.top), Math.max(HEIGHT - box.height, box.top))
          const across = snapped([left, left + box.width / 2, left + box.width], lines.x)
          const down = snapped([top, top + box.height / 2, top + box.height], lines.y)
          translate(
            hand.shift.x + left + across.by - box.left, hand.shift.y + top + down.by - box.top)
          guide(across.line, down.line)
        }
        const size = (x, y) => {
          const { box, lines, corner } = hand, isDown = corner[0] === 's', isRight = corner[1] === 'e'
          const right = box.left + box.width, bottom = box.top + box.height
          const across = snapped([(isRight ? right : box.left) + x], lines.x)
          const down = snapped([(isDown ? bottom : box.top) + y], lines.y)
          const wide = box.width + (isRight ? 1 : -1) * (x + across.by)
          const high = box.height + (isDown ? 1 : -1) * (y + down.by)
          const width = between(wide, LEAST.width, Math.max(isRight ? WIDTH - box.left : right, LEAST.width))
          const height = between(
            high, LEAST.height, Math.max(isDown ? HEIGHT - box.top : bottom, LEAST.height))
          const isDrawn = /^(TABLE|X-CHART)$/.test(chosen.tagName)
          lay({
            // Words may need more height than they are given, and a picture doesn't.
            ...(isDrawn ? { height: px(height) } : { 'min-height': px(height), height: 'auto' }),
            width: px(width), 'max-width': 'none', 'max-height': 'none',
            flex: 'none', 'align-self': 'start',
            'margin-right': px(hand.right), 'margin-bottom': px(hand.bottom),
          })
          // The longest word is the least it can be wide. A chart is drawn anew.
          if (chosen.tagName === 'X-CHART') lamplighter.charts.draw()
          const over = chosen.tagName === 'X-CHART' ? 0 : chosen.scrollWidth - chosen.clientWidth
          if (over > 0) lay({ width: px(width + over) })
          // The room it had stays, so nothing beside it moves.
          const now = rectOf(chosen)
          const margins = { x: hand.right + box.width - now.width, y: hand.bottom + box.height - now.height }
          const leave = () => lay({ 'margin-right': px(margins.x), 'margin-bottom': px(margins.y) })
          leave()
          // Between two blocks only the larger margin counts, so it may take more.
          const steps = hand.beside.map(({ element, was }) => {
            const at = rectOf(element)
            return { x: at.left - was.left, y: at.top - was.top }
          })
          const step = axis => steps.map(each => each[axis]).find(by => Math.abs(by) > 1) ?? 0
          if (step('x') || step('y')) {
            margins.x -= step('x')
            margins.y -= step('y')
            leave()
          }
          // The corner across from the one in the hand stays where it is.
          translate(hand.shift.x, hand.shift.y)
          const at = rectOf(chosen)
          translate(
            hand.shift.x + (isRight ? box.left : right - at.width) - at.left,
            hand.shift.y + (isDown ? box.top : bottom - at.height) - at.top)
          guide(across.line, down.line)
        }
        const letGo = () => {
          const { moved, next, style } = hand
          hand = null
          guide(null, null)
          if (moved) sendStyle(style)
          else if (next) choose(next)
          place()
          settleSoon()
        }
        const takeBack = () => {
          if (hand.before === null) chosen.removeAttribute('style')
          else chosen.setAttribute('style', hand.before)
          hand = null
          guide(null, null)
          place()
          settleSoon()
        }

        const colorIn = name => {
          const style = { [isBox(chosen) ? 'color' : 'background']: `var(--${name})` }
          give(style)
          sendStyle(style)
        }
        const bringForward = () => {
          const level = element => Number(getComputedStyle(element).zIndex) || 0
          const top = Math.max(0, ...others(chosen).map(level))
          if (level(chosen) > top) return
          const isFixed = getComputedStyle(chosen).position === 'static'
          const style = {
            'z-index': String(Math.min(top + 1, HIGHEST)), ...(isFixed && { position: 'relative' }),
          }
          give(style)
          sendStyle(style)
        }

        // The box to type in: the thing itself, or the first words on a card.
        const isText = element => isBox(element) && element.tagName !== 'X-CHART'
        const textIn = element => isText(element) ? element
          : [...element.querySelectorAll('[data-part]')].find(isText) ?? null
        const type = element => {
          choose(element)
          typed = {
            element, own: new Set(element.querySelectorAll('*')), draft: null,
            hasFirmSpaces: element.textContent.includes('\u00a0'),
          }
          typed.before = htmlOf(element)
          element.contentEditable = 'true'
          element.focus()
          place()
        }
        const escaped = text =>
          text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
        const isEmpty = html => !html.replace(/<[^>]*>/g, '').trim()
        // The box as the service keeps one. What the editor put in by itself, such as
        // a style that keeps a pasted size, is left out.
        const htmlOf = node => {
          if (node.nodeType === Node.TEXT_NODE) {
            const text = typed.hasFirmSpaces ? node.data : node.data.replace(/\u00a0/g, ' ')
            return escaped(text)
          }
          if (node.nodeType !== Node.ELEMENT_NODE) return ''
          // The last break of a block shows nothing. The editor puts one there to
          // keep an empty line open.
          const holdsLines = node.parentNode === typed.element || /^(LI|T[DH])$/.test(node.parentNode.tagName)
          if (node.tagName === 'BR') return !node.nextSibling && holdsLines ? '' : '<br>'
          const inside = [...node.childNodes].map(htmlOf).join('')
          const name = { STRONG: 'b', EM: 'i' }[node.tagName] ?? node.tagName.toLowerCase()
          const isOwn = node === typed.element || typed.own.has(node)
          if (!isOwn && name !== 'li') {
            if (name === 'b' || name === 'i') return `<${name}>${inside}</${name}>`
            return name === 'div' || name === 'p' ? `<br>${inside}` : inside
          }
          const kept = ['class', 'style', 'colspan', 'rowspan'].filter(each => node.getAttribute(each))
          const quoted = each => escaped(node.getAttribute(each)).replace(/"/g, '&quot;')
          const attributes = kept.map(each => ` ${each}="${quoted(each)}"`).join('')
          return `<${name}${attributes}>${inside}</${name}>`
        }
        const keepDraft = () => {
          if (!typed) return
          typed.draft = null
          const html = htmlOf(typed.element)
          tell({
            change: 'draft', part: typed.element.dataset.part,
            ...(html !== typed.before && !isEmpty(html) && { html }),
          })
        }
        const finish = () => {
          if (!typed) return
          const { element, before, draft } = typed, html = htmlOf(element), { part } = element.dataset
          clearTimeout(draft)
          typed = null
          element.removeAttribute('contenteditable')
          getSelection().removeAllRanges()
          if (html === before) tell({ change: 'draft', part })
          else if (isEmpty(html)) {
            send({ change: 'remove', part })
            choose(null)
          } else send({ change: 'write', part, html })
          place()
          settleSoon()
        }
        // The longest text a paste brings in. A slide holds far less.
        const LONGEST_PASTE = 20000
        const itemAt = event => {
          const node = event.getTargetRanges()[0]?.startContainer
          return (node?.nodeType === Node.ELEMENT_NODE ? node : node?.parentElement)?.closest('li')
        }
        // A heading is bold as it is, and a part of it that isn't can't be kept.
        const canMark = name =>
          /italic$/i.test(name) || (/bold$/i.test(name) && !/^H/.test(typed.element.tagName))
        const before = event => {
          // Nothing on a slide takes words but the box that is typed in.
          if (!typed) return event.preventDefault()
          if (event.inputType === 'insertParagraph') {
            const item = itemAt(event)
            // An empty item would end the list, and the box is the list.
            if (item?.textContent.trim()) return
            event.preventDefault()
            if (!item) document.execCommand('insertLineBreak')
          } else if (/^insertFrom(Paste|Drop|Yank)/.test(event.inputType)) {
            // Only words come in, so the slide keeps one look.
            event.preventDefault()
            const text = event.dataTransfer?.getData('text/plain') ?? event.data ?? ''
            const lines = text.slice(0, LONGEST_PASTE).split('\n').map(line => line.trim())
            lines.filter(Boolean).forEach((line, at) => {
              if (at) document.execCommand('insertLineBreak')
              document.execCommand('insertText', false, line)
            })
          } else if (/^format/.test(event.inputType) && !canMark(event.inputType)) event.preventDefault()
        }

        // A box that is typed in goes back to its place at once, or its words would
        // be saved with the style that was refused.
        const unstyle = element => {
          const page = new DOMParser().parseFromString(shown.text, 'text/html')
          const was = page.querySelector('[data-slides] template').content
            .querySelector(`[data-part="${CSS.escape(element.dataset.part)}"]`)?.getAttribute('style')
          if (was) element.setAttribute('style', was)
          else element.removeAttribute('style')
          place()
        }

        const clearNote = () => { note.hidden = true }
        const showNote = text => {
          note.textContent = text
          note.hidden = false
        }

        // A version comes in only once nothing is in the hand, typed or on its way,
        // so it never takes away what you are doing.
        const settleSoon = () => setTimeout(settle)
        const settle = () => {
          if (hand || typed || open.size || !held || held.version < needs) return
          const kept = chosen && nameOf(chosen), words = note.hidden ? null : note.textContent
          shown = held
          held = null
          lamplighter.stage.fill(shown.text)
          const { slide, row } = parts()
          row.append(plus)
          const slides = [...slide.parentNode.querySelectorAll('section')]
          const after = slides.findIndex(each => each.dataset.part === addedAfter)
          if (addedAfter && after >= 0) lamplighter.stage.show(String(after + 2))
          else choose(kept && find(kept))
          addedAfter = null
          if (words) showNote(words)
        }

        const down = event => {
          if (!event.isTrusted || event.button !== 0 || hand) return
          const path = event.composedPath()
          if (typed) {
            if (path.includes(typed.element)) return
            finish()
          }
          if (path.includes(bar)) return event.preventDefault()
          const corner = path[0].dataset?.corner
          if (corner) {
            event.preventDefault()
            return grab(event, corner, null)
          }
          const things = thingsAt(path)
          if (!things.length) return choose(null)
          const box = things.at(-1)
          // The browser puts the caret where the press is, once the box takes words.
          if (event.detail === 2 && isText(box)) return type(box)
          event.preventDefault()
          // A press on a chosen card goes on to what is on it.
          const at = things.indexOf(chosen)
          if (at < 0) choose(things[0])
          grab(event, null, at < 0 ? null : things[at + 1])
        }
        const press = event => {
          const button = event.target.closest('button')
          if (!event.isTrusted || !button || !chosen) return
          if (button.dataset.color) colorIn(button.dataset.color)
          const isMenu = button.dataset.do === 'color' && menu.hidden
          menu.hidden = !isMenu
          const colors = getComputedStyle(parts().slide)
          for (const each of menu.children)
            each.firstChild.style.background = colors.getPropertyValue(`--${each.dataset.color}`)
          if (button.dataset.do === 'type') {
            const box = textIn(chosen)
            type(box)
            getSelection().selectAllChildren(box)
          } else if (button.dataset.do === 'forward') bringForward()
          else if (button.dataset.do === 'say') lamplighter.comments.press(chosen)
        }
        const key = event => {
          if (!event.isTrusted || event.isComposing) return
          if (event.key === 'Escape') {
            if (hand) takeBack()
            else if (typed) finish()
            else choose(null)
            return
          }
          const mark = { b: 'bold', i: 'italic' }[event.key.toLowerCase()]
          if (!typed || !mark || !event.metaKey || event.shiftKey || event.altKey || event.ctrlKey) return
          event.preventDefault()
          if (canMark(mark)) document.execCommand(mark)
        }

        const LOOK = `
          .tools, .tools * { box-sizing: border-box }
          .tools [hidden], .tools[hidden], .note[hidden] { display: none !important }
          .tools { position: absolute; inset: 0; pointer-events: none;
            font: 13px -apple-system, system-ui, sans-serif; color: #1e1c19 }
          .round { position: absolute; border: 2px solid #2f74d0 }
          [data-corner] { position: absolute; width: 12px; height: 12px; margin: -6px 0 0 -6px;
            border: 2px solid #2f74d0; border-radius: 50%; background: #fff; pointer-events: auto }
          [data-corner=nw], [data-corner=se] { cursor: nwse-resize }
          [data-corner=ne], [data-corner=sw] { cursor: nesw-resize }
          .line { position: absolute; width: 1px; height: 1px; background: #1e1c19 }
          .bar { position: absolute; display: flex; align-items: center; height: 42px; padding: 0 6px;
            border: 1px solid #e1ddd6; border-radius: 12px; background: #fff; white-space: nowrap;
            box-shadow: 0 6px 24px rgb(33 31 28 / .14); pointer-events: auto }
          .bar button { height: 30px; padding: 0 10px; border: 0; border-radius: 8px; background: none;
            font: inherit; color: inherit }
          .bar button:hover { background: #f3f1ed }
          .bar button[data-do=say] { min-width: 170px; margin-left: 6px; border-radius: 0 8px 8px 0;
            border-left: 1px solid #e1ddd6; color: #6f6a62; text-align: left }
          .menu { position: absolute; left: 6px; top: 46px; display: grid; padding: 6px;
            border: 1px solid #e1ddd6; border-radius: 12px; background: #fff;
            box-shadow: 0 6px 24px rgb(33 31 28 / .14) }
          .menu button { display: flex; align-items: center; gap: 8px }
          .menu i { width: 14px; height: 14px; border-radius: 50%; border: 1px solid #e1ddd6 }
          .note { position: absolute; left: 50%; bottom: 12px; transform: translateX(-50%);
            max-width: 90%; padding: 8px 14px; border: 1px solid #e1ddd6; border-radius: 10px;
            background: #fff; font: 13px -apple-system, system-ui, sans-serif; color: #1e1c19 }
          nav .plus { position: sticky; right: -28px; z-index: 1; display: grid; place-items: center;
            width: 32px; box-shadow: none; background: #fff;
            font: 22px -apple-system, system-ui, sans-serif; color: #1e1c19 }
        `
        const sheet = css => {
          const made = new CSSStyleSheet()
          made.replaceSync(css)
          return made
        }
        // Makes the tools round a chosen thing, once.
        const begin = ({ words }) => {
          document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet(LOOK)]
          parts().slide.getRootNode().adoptedStyleSheets =
            [sheet('[contenteditable] { outline: none; cursor: text }')]
          tools = make('div', { class: 'tools' })
          tools.append(make('div', { class: 'round' }), make('div', { class: 'line' }),
            make('div', { class: 'line' }),
            ...CORNERS.map(corner => make('div', { 'data-corner': corner })))
          bar = make('div', { class: 'bar', role: 'toolbar' })
          for (const each of ['type', 'color', 'forward', 'say'])
            if (words[each]) bar.append(make('button', { 'data-do': each }, words[each]))
          menu = make('div', { class: 'menu' })
          for (const name of COLORS) {
            const button = make('button', { 'data-color': name }, words[name]), dot = make('i')
            button.prepend(dot)
            menu.append(button)
          }
          bar.append(menu)
          tools.append(bar)
          note = make('div', { class: 'note', role: 'status' })
          plus = make('button', { class: 'plus', 'aria-label': words.add, title: words.add }, '+')
          const { stage, row } = parts()
          stage.append(tools, note)
          row.append(plus)
          guide(null, null)
          choose(null)

          bar.addEventListener('click', press)
          plus.addEventListener('click', event => {
            if (!event.isTrusted || addedAfter) return
            finish()
            addedAfter = parts().slide.dataset.part
            send({ change: 'add', after: addedAfter })
          })
          addEventListener('mousedown', down, true)
          addEventListener('mousemove', event => {
            if (!event.isTrusted || !hand) return
            // The button was let go where the page couldn't see it. `which` is the
            // button this event itself tells of, and `buttons` may be later than it.
            if (event.which === 1) move(event)
            else letGo()
          }, true)
          addEventListener('mouseup', event => {
            if (event.isTrusted && event.button === 0 && hand) letGo()
          }, true)
          addEventListener('keydown', key, true)
          const deck = parts().slide.getRootNode()
          deck.addEventListener('beforeinput', before)
          deck.addEventListener('input', () => {
            if (!typed) return
            place()
            // Not put off by the next key, so what is kept is never old.
            typed.draft ??= setTimeout(keepDraft, 200)
          })
          // WebKit says this when the keyboard goes to another part of the app.
          deck.addEventListener('blur', finish, true)
          new ResizeObserver(place).observe(stage)
          lamplighter.stage.follow(() => {
            if (hand) takeBack()
            finish()
            choose(null)
          })
        }

        return {
          keyboardLeft: finish,
          // Takes in a version of the slides, and shows it as soon as it can.
          fill: text => {
            const given = JSON.parse(text)
            if (!tools && given.words) begin(given)
            if (!tools) return lamplighter.stage.fill(given.text)
            if (given.version < (held ?? shown)?.version) return
            held = given
            settle()
          },
          // The change with this id is in this version. With `undo` it isn't saved,
          // and the page shows again what is.
          answered: text => {
            const { id, version, note: why, undo } = JSON.parse(text)
            if (!open.delete(id)) return
            needs = Math.max(needs, version)
            if (undo) {
              held ??= shown
              addedAfter = null
              if (typed) unstyle(typed.element)
            }
            if (why) showNote(why)
            settle()
          },
        }
        """#
}
