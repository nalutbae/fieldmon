/* FieldMon 사용설명서 — 검색 · 테마 · 모바일 메뉴 · 그림 확대 · 현재 절 표시.
 * 외부 라이브러리 없이 동작하고, file:// 로 열어도 된다 (검색 색인은 search-index.js 에 포함). */
(function () {
  'use strict'

  // ---------- 테마 ----------
  var root = document.documentElement
  var themeBtn = document.querySelector('.theme-btn')
  function currentTheme() {
    if (root.dataset.theme) return root.dataset.theme
    return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
  }
  if (themeBtn) {
    themeBtn.addEventListener('click', function () {
      var next = currentTheme() === 'dark' ? 'light' : 'dark'
      root.dataset.theme = next
      try { localStorage.setItem('fm-doc-theme', next) } catch (e) { /* 저장 불가 환경 */ }
    })
  }

  // ---------- 모바일 메뉴 ----------
  var menuBtn = document.querySelector('.menu-btn')
  if (menuBtn) {
    menuBtn.addEventListener('click', function () {
      var open = document.body.classList.toggle('nav-open')
      menuBtn.setAttribute('aria-expanded', String(open))
    })
    document.querySelectorAll('.sidebar a').forEach(function (a) {
      a.addEventListener('click', function () { document.body.classList.remove('nav-open') })
    })
  }

  // ---------- 검색 ----------
  var input = document.getElementById('search')
  var box = document.getElementById('search-results')
  var index = window.FM_SEARCH || []
  var selected = -1

  function escapeHtml(s) {
    return s.replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c] })
  }
  function highlight(text, terms) {
    var out = escapeHtml(text)
    terms.forEach(function (t) {
      if (!t) return
      var re = new RegExp('(' + t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + ')', 'gi')
      out = out.replace(re, '<mark>$1</mark>')
    })
    return out
  }
  function snippet(text, term) {
    var i = text.toLowerCase().indexOf(term)
    if (i < 0) return text.slice(0, 110)
    var start = Math.max(0, i - 40)
    return (start > 0 ? '…' : '') + text.slice(start, start + 130) + (start + 130 < text.length ? '…' : '')
  }
  function search(q) {
    var terms = q.toLowerCase().split(/\s+/).filter(Boolean)
    if (!terms.length) return []
    var hits = []
    index.forEach(function (e) {
      var head = (e.t + ' ' + e.s).toLowerCase()
      var body = e.x.toLowerCase()
      var score = 0
      for (var i = 0; i < terms.length; i++) {
        var t = terms[i]
        var inHead = head.indexOf(t) >= 0
        var inBody = body.indexOf(t) >= 0
        if (!inHead && !inBody) return
        score += (inHead ? 10 : 0) + (inBody ? 1 : 0)
      }
      hits.push({ e: e, score: score })
    })
    hits.sort(function (a, b) { return b.score - a.score })
    return hits.slice(0, 12).map(function (h) { return { e: h.e, terms: terms } })
  }
  function render(results) {
    selected = -1
    if (!input.value.trim()) { box.hidden = true; return }
    if (!results.length) {
      box.innerHTML = '<div class="empty">"' + escapeHtml(input.value) + '" 에 대한 결과가 없습니다</div>'
      box.hidden = false
      return
    }
    box.innerHTML = results.map(function (r) {
      var section = r.e.s ? r.e.s : '개요'
      return '<a role="option" href="' + r.e.u + '"><span class="r-title">' + highlight(section, r.terms) +
        '<small>' + escapeHtml(r.e.t) + '</small></span><span class="r-snip">' +
        highlight(snippet(r.e.x, r.terms[0]), r.terms) + '</span></a>'
    }).join('')
    box.hidden = false
  }
  function move(delta) {
    var items = box.querySelectorAll('a')
    if (!items.length) return
    selected = (selected + delta + items.length) % items.length
    items.forEach(function (a, i) { a.setAttribute('aria-selected', String(i === selected)) })
    items[selected].scrollIntoView({ block: 'nearest' })
  }
  if (input && box) {
    input.addEventListener('input', function () { render(search(input.value)) })
    input.addEventListener('keydown', function (ev) {
      if (ev.key === 'ArrowDown') { ev.preventDefault(); move(1) }
      else if (ev.key === 'ArrowUp') { ev.preventDefault(); move(-1) }
      else if (ev.key === 'Enter') {
        var items = box.querySelectorAll('a')
        var target = items[selected >= 0 ? selected : 0]
        if (target) window.location.href = target.getAttribute('href')
      } else if (ev.key === 'Escape') { input.value = ''; box.hidden = true; input.blur() }
    })
    document.addEventListener('click', function (ev) {
      if (!box.contains(ev.target) && ev.target !== input) box.hidden = true
    })
    document.addEventListener('keydown', function (ev) {
      if (ev.key === '/' && document.activeElement !== input && !/INPUT|TEXTAREA/.test(document.activeElement.tagName)) {
        ev.preventDefault()
        input.focus()
      }
    })
  }

  // ---------- 그림 확대 ----------
  var lightbox = document.getElementById('lightbox')
  if (lightbox) {
    var lbImg = lightbox.querySelector('img')
    var lbCap = lightbox.querySelector('p')
    document.querySelectorAll('article figure:not(.diagram) img').forEach(function (img) {
      img.addEventListener('click', function () {
        lbImg.src = img.currentSrc || img.src
        lbImg.alt = img.alt
        var cap = img.closest('figure').querySelector('figcaption')
        lbCap.textContent = cap ? cap.textContent : img.alt
        lightbox.hidden = false
      })
    })
    lightbox.addEventListener('click', function () { lightbox.hidden = true })
    document.addEventListener('keydown', function (ev) { if (ev.key === 'Escape') lightbox.hidden = true })
  }

  // ---------- 현재 절 표시 (오른쪽 목차) ----------
  var tocLinks = document.querySelectorAll('.page-toc a')
  if (tocLinks.length && 'IntersectionObserver' in window) {
    var byId = {}
    tocLinks.forEach(function (a) { byId[decodeURIComponent(a.getAttribute('href').slice(1))] = a })
    var observer = new IntersectionObserver(function (entries) {
      entries.forEach(function (en) {
        if (en.isIntersecting && byId[en.target.id]) {
          tocLinks.forEach(function (a) { a.classList.remove('current') })
          byId[en.target.id].classList.add('current')
        }
      })
    }, { rootMargin: '-70px 0px -70% 0px' })
    document.querySelectorAll('article h2[id], article h3[id]').forEach(function (h) { observer.observe(h) })
  }
})()
