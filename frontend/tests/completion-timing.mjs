// Shared real-browser timing probe. No API interception or fixture data here.
export async function measureCompletion(page, prefix) {
  if (!/^[a-z0-9]{2,40}$/i.test(prefix)) throw new Error('Use a 2–40 character ASCII prefix')
  const input = page.getByRole('combobox')
  // Start each measurement with an empty field; the last character is a real key.
  await input.fill('')
  await input.fill(prefix.slice(0,-1))
  await page.waitForTimeout(150)
  await page.evaluate(expected => {
    const field = document.getElementById('search-input')
    const list = document.getElementById('suggestions')
    if (!field || !list) throw new Error('Search interface not found')
    window.__completionMeasurement = new Promise(resolve => {
      let start = null, frame = 0
      const cleanup = () => {
        clearTimeout(deadline)
        observer.disconnect()
        field.removeEventListener('input', onInput, true)
        cancelAnimationFrame(frame)
      }
      const finish = value => { cleanup(); resolve(value) }
      const onInput = () => {
        if (field.value === expected) start = performance.now()
      }
      const read = () => {
        if (start === null || list.hidden || field.value !== expected) return
        const options = [...list.querySelectorAll('[role=option] span')].map(node=>node.textContent.trim())
        if (!options.length || !options.every(term=>term.toLowerCase().startsWith(expected.toLowerCase()))) return
        // Confirm that the updated options survive a rendering opportunity.
        cancelAnimationFrame(frame)
        frame = requestAnimationFrame(() => {
          frame = requestAnimationFrame(() => {
            if (list.hidden || field.value !== expected) return
            const visible = [...list.querySelectorAll('[role=option] span')].map(node=>node.textContent.trim())
            if (JSON.stringify(visible) === JSON.stringify(options)) {
              finish({prefix:expected, elapsed_ms:performance.now()-start, suggestions:visible})
            }
          })
        })
      }
      const observer = new MutationObserver(read)
      observer.observe(list,{childList:true,subtree:true,attributes:true,attributeFilter:['hidden']})
      field.addEventListener('input',onInput,true)
      const deadline = setTimeout(()=>finish({prefix:expected,error:'No matching visible suggestions within 5 seconds'}),5000)
    })
  }, prefix)
  await input.pressSequentially(prefix.slice(-1))
  return await page.evaluate(() => window.__completionMeasurement)
}
