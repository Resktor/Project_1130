// The optional panel is separate from the classroom. All grading stays on the server.
function practicePanel({ $, api, wrap, connect, refresh }) {
  const names = { keyword: '关键词', starter: '句首或句型', recall: '自主回想' }
  const reasons = {
    teacher_easy: '教师指定基础难度', teacher_hard: '教师指定挑战难度',
    independent_transfer: '已有跨课独立答对记录', independent_errors: '独立作答仍需练习',
    recent_support: '近期多次使用提示', repeated_error: '本课需巩固',
    default: '按当前题目提供帮助'
  }
  const triggers = {
    raised_hand: '看到你举手了，需要一点提示吗？',
    recognition: '连续两次没听清，要试试文字输入吗？',
    review_due: '有一道到期复习题，想先练一下吗？',
    repeated_error: '这一步可以换个思路，需要一点提示吗？',
    idle: '需要一点提示吗？也可以继续自己想。'
  }
  let current, sid, settings, pendingAck, editing = false, readOnly = false
  let queue = Promise.resolve()
  const active = () => current?.config.mode === 'practice'
  const running = () => active() && !readOnly && current.status === 'running' && !!current.snapshot.coach
  const report = error => { $('msg').textContent = error.message }
  const prefsPath = student => 'students/' + encodeURIComponent(student) + '/preferences?source=simulated'

  api('health').then(data => { $('practiceOpen').hidden = !data.practice }).catch(report)

  function setup(show) {
    $('practiceOpen').setAttribute('aria-expanded', String(show))
    $('practiceSetup').hidden = !show
  }
  $('token').addEventListener('input', () => {
    settings = null
    setup(false)
  })
  $('practiceOpen').onclick = wrap(async () => {
    if (!$('practiceSetup').hidden) return setup(false)
    if (!$('token').value) throw Error('请先输入本次启动的令牌。')
    const student = active() ? current.student : 'practice'
    settings = { student, ...await api(prefsPath(student)) }
    $('proactive').checked = settings.proactive
    $('reviews').checked = settings.review_enabled
    $('reviews').disabled = !settings.proactive
    $('startPractice').disabled = active() && current.status === 'running'
    $('saved').textContent = ''
    setup(true)
  })
  $('proactive').onchange = () => {
    $('reviews').disabled = !$('proactive').checked
    $('saved').textContent = ''
  }
  $('reviews').onchange = () => { $('saved').textContent = '' }

  async function save() {
    if (!settings || readOnly) return
    const { student, preferred_format, revision } = settings
    const body = {
      expected_revision: revision, preferred_format,
      proactive: $('proactive').checked, review_enabled: $('reviews').checked
    }
    const result = await api(prefsPath(student), body, undefined, 'PUT')
    settings = { student, ...result }
    if (active()) await refresh()
    $('saved').textContent = '已保存'
  }
  $('savePreferences').onclick = wrap(save)
  $('practiceSetup').onsubmit = wrap(async () => {
    if ($('startPractice').disabled || !settings || readOnly) return
    $('startPractice').disabled = true
    try {
      await save()
      const session = await api('sessions', { student: settings.student, mode: 'practice', skill: 'speaking' })
      await waitForJob(await api('agents/' + session.id + '/start', {}))
      $('sid').value = session.id
      setup(false)
      return connect()
    } finally {
      $('startPractice').disabled = active() && current.status === 'running'
    }
  })

  // Serialize input boundaries and acknowledgements, never sending a draft.
  async function waitForJob(job) {
    const end = Date.now() + 10000
    while (['pending', 'running'].includes(job.status)) {
      if (Date.now() > end) throw Error('提交仍在处理中，请重新连接查看课堂状态。')
      await new Promise(resolve => setTimeout(resolve, 45))
      job = await api('executions/' + job.id)
    }
    if (job.status === 'completed') return
    if (job.result?.status === 422) throw Error('请只填写题目中缺少的英文单词或数字。')
    throw Error('课堂状态已经变化，请核对当前题目。')
  }

  function submit(body) {
    const target = sid
    const task = current?.snapshot.task
    const run = queue.then(async () => {
      if (!running() || target !== sid) throw Error('请先恢复练习。')
      const s = await api('sessions/' + target)
      if (readOnly || target !== sid) return
      if (s.snapshot.task !== task && body.type !== 'activity') throw Error('已切换题目，请核对后再提交。')
      if (body.offer_id && s.snapshot.coach?.offer?.id !== body.offer_id) return
      if (body.response === 'shown' && (editing || document.hidden || s.snapshot.coach.offer.status !== 'pending')) return
      const payload = {version: s.version, ...body}
      const job = await api('sessions/' + target + '/events', payload)
      try { await waitForJob(job) }
      finally { if (target === sid && !readOnly) await refresh() }
    })
    queue = run.catch(() => {})
    return run
  }

  function activity(value) {
    if (running()) return submit({type: 'activity', activity: value})
    return Promise.resolve()
  }
  $('answer').addEventListener('input', () => {
    if (!running() || editing) return
    editing = true
    $('invitation').hidden = true
    activity('editing_start').catch(report)
  })
  function endEditing() {
    if (!editing) return
    editing = false
    activity('editing_end').catch(report)
  }
  $('answer').addEventListener('blur', endEditing)
  $('send').addEventListener('submit', endEditing, true)
  document.addEventListener('visibilitychange', () => {
    if (!running()) return
    $('invitation').hidden = true
    activity(document.hidden ? 'hidden' : 'foreground').catch(report)
  })

  function response(value) {
    const offer = current?.snapshot.coach?.offer
    if (offer) return submit({ type: 'offer_response', offer_id: offer.id, response: value })
  }
  $('coachAccept').onclick = wrap(() => response('accepted'))
  $('coachDecline').onclick = $('reviewSkip').onclick = wrap(() => response('dismissed'))
  $('quiet').onclick = wrap(() => activity(current.snapshot.coach.quiet ? 'quiet_off' : 'quiet_on'))
  $('reviewForm').onsubmit = wrap(async () => {
    const text = $('reviewAnswer').value.trim()
    if (!text) return
    await submit({ type: 'review_answer', text, offer_id: current.snapshot.coach.offer.id })
  })

  function acknowledge(offer) {
    if (pendingAck === offer.id) return
    pendingAck = offer.id
    // Wait for a visible frame. An invitation in a hidden tab consumes no budget.
    requestAnimationFrame(() => requestAnimationFrame(async () => {
      try {
        if (!running() || document.hidden || editing || $('invitation').hidden ||
            current.snapshot.coach?.offer?.id !== offer.id) return
        await response('shown')
      } catch (error) { report(error) }
      finally { if (pendingAck === offer.id) pendingAck = null }
    }))
  }

  function render(s) {
    if (readOnly || s.id !== sid || (current && s.version < current.version)) return false
    const first = !current
    current = s
    const x = s.snapshot, c = x.coach
    if (first) $('statePanel').open = !active()
    $('coach').hidden = !active() || !c
    $('startPractice').disabled = active() && s.status === 'running'
    const review = running() && c.review
    $('send').hidden = $('routes').hidden = !!review || (active() && !running())
    if (!active() || !c) return true
    const workshop = x.lesson.workshop
    $('lessonLine').textContent = x.completed ? 'Practice complete!' : workshop.line
    $('lessonGoal').textContent = x.completed ? '本次练习已完成。' : workshop.goal
    const plan = c.plan
    const timing = !c.proactive ? '主动提示已关闭' : c.quiet ? '本课安静' :
      '等待 ' + c.wait_seconds + ' 秒 · 已展示 ' + c.shown_count + '/3 次'
    $('coachPlan').textContent = [timing, names[plan.strategy], reasons[plan.reason]].join(' · ')
    $('quiet').setAttribute('aria-pressed', String(!!c.quiet))
    $('quiet').textContent = c.quiet ? '退出安静模式' : '本课安静'
    $('coachControls').hidden = !running()
    $('coachText').textContent = running() ? [c.hint, c.feedback, workshop.assistance].filter(Boolean).join('  ') : ''
    $('reviewBlock').hidden = !review
    if (review) $('reviewPrompt').textContent = review.prompt
    else $('reviewAnswer').value = ''
    const offer = c.offer
    const visible = running() && !editing && !document.hidden && !review && !!offer
    $('invitation').hidden = !visible
    if (visible) {
      $('invitationText').textContent = triggers[offer.reason]
      $('coachAccept').textContent = offer.concept ? '开始复习' : offer.strategy === 'switch_text' ? '切换文字' : '查看提示'
      $('coachDecline').textContent = offer.concept ? '明天再练' : '暂时不用'
      $('coachAccept').disabled = $('coachDecline').disabled = offer.status !== 'shown'
      if (offer.status === 'pending') acknowledge(offer)
    }
    return true
  }

  function replay(value = true) {
    readOnly = value
    document.body.classList.toggle('replaying', value)
    for (const id of ['send','routes','controls','focus','practiceSetup','coach','practiceOpen','create']) $(id).inert = value
    if (value) $('invitation').hidden = true
  }
  function live(id) {
    replay(false)
    setup(false)
    if (sid !== id) $('answer').value = ''
    sid = id
    current = null
    editing = false
    pendingAck = null
  }
  return { active, render, submit, replay, live }
}
