/*
 * qrcode.js — 오프라인 QR 부호기 (핏샘 v2, DECISIONS §67).
 *
 * 교실은 인터넷이 없을 수 있어 외부 라이브러리를 받지 않고 여기서 만든다.
 * 범위는 참여 주소 하나를 싣는 데 필요한 만큼이다:
 *   - 바이트 모드(UTF-8), 오류 정정 M, 버전 1–10 (최대 213바이트)
 *   - 마스크 8개를 모두 그려 보고 벌점이 가장 낮은 것을 고른다 (ISO/IEC 18004 8.8.2)
 *
 * 쓰는 법:
 *   const qr = FitsamQR.encode("http://192.168.0.12:8000/join");
 *   qr.size; qr.dark(row, col);
 *   FitsamQR.draw(canvas, "http://...", { scale: 6, margin: 4 });
 *
 * 외부 의존 없음. 전역 하나(FitsamQR)만 둔다. Node 에서는 module.exports.
 */
(function (root) {
  "use strict";

  // 버전별 [블록 수, 블록당 데이터 코드워드] 묶음과 블록당 EC 코드워드 (M 레벨)
  var BLOCKS_M = {
    1: { ec: 10, groups: [[1, 16]] },
    2: { ec: 16, groups: [[1, 28]] },
    3: { ec: 26, groups: [[1, 44]] },
    4: { ec: 18, groups: [[2, 32]] },
    5: { ec: 24, groups: [[2, 43]] },
    6: { ec: 16, groups: [[4, 27]] },
    7: { ec: 18, groups: [[4, 31]] },
    8: { ec: 22, groups: [[2, 38], [2, 39]] },
    9: { ec: 22, groups: [[3, 36], [2, 37]] },
    10: { ec: 26, groups: [[4, 43], [1, 44]] },
  };
  var ALIGN = {
    1: [], 2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34],
    7: [6, 22, 38], 8: [6, 24, 42], 9: [6, 26, 46], 10: [6, 28, 50],
  };
  var EC_LEVEL_M = 0; // 형식 정보의 두 비트 (L=01, M=00, Q=11, H=10)

  // ---------------------------------------------------------------- GF(256)
  var EXP = new Array(512);
  var LOG = new Array(256);
  (function () {
    var x = 1;
    for (var i = 0; i < 255; i++) {
      EXP[i] = x;
      LOG[x] = i;
      x <<= 1;
      if (x & 0x100) x ^= 0x11d;
    }
    for (var j = 255; j < 512; j++) EXP[j] = EXP[j - 255];
  })();

  function mul(a, b) {
    if (a === 0 || b === 0) return 0;
    return EXP[LOG[a] + LOG[b]];
  }

  function generator(degree) {
    var poly = [1];
    for (var i = 0; i < degree; i++) {
      var next = new Array(poly.length + 1).fill(0);
      for (var j = 0; j < poly.length; j++) {
        next[j] ^= poly[j];
        next[j + 1] ^= mul(poly[j], EXP[i]);
      }
      poly = next;
    }
    return poly;
  }

  function reedSolomon(data, degree) {
    var gen = generator(degree);
    var rem = new Array(degree).fill(0);
    for (var i = 0; i < data.length; i++) {
      var factor = data[i] ^ rem[0];
      rem.shift();
      rem.push(0);
      for (var j = 0; j < degree; j++) rem[j] ^= mul(gen[j + 1], factor);
    }
    return rem;
  }

  // ---------------------------------------------------------------- 데이터
  function utf8(text) {
    if (typeof TextEncoder !== "undefined") return Array.from(new TextEncoder().encode(text));
    return Array.from(Buffer.from(text, "utf8"));
  }

  function capacity(version) {
    var spec = BLOCKS_M[version];
    var total = 0;
    spec.groups.forEach(function (g) { total += g[0] * g[1]; });
    return total;
  }

  function pickVersion(length) {
    for (var v = 1; v <= 10; v++) {
      var countBits = v < 10 ? 8 : 16;
      if (4 + countBits + length * 8 <= capacity(v) * 8) return v;
    }
    throw new Error("QR_TOO_LONG");
  }

  function dataCodewords(bytes, version) {
    var bits = [];
    function put(value, n) {
      for (var i = n - 1; i >= 0; i--) bits.push((value >>> i) & 1);
    }
    put(4, 4); // 바이트 모드 0100
    put(bytes.length, version < 10 ? 8 : 16);
    bytes.forEach(function (b) { put(b, 8); });
    var limit = capacity(version) * 8;
    for (var t = 0; t < 4 && bits.length < limit; t++) bits.push(0);
    while (bits.length % 8) bits.push(0);
    var words = [];
    for (var i = 0; i < bits.length; i += 8) {
      var w = 0;
      for (var k = 0; k < 8; k++) w = (w << 1) | bits[i + k];
      words.push(w);
    }
    var pad = [0xec, 0x11];
    for (var p = 0; words.length < capacity(version); p++) words.push(pad[p % 2]);
    return words;
  }

  function interleave(words, version) {
    var spec = BLOCKS_M[version];
    var blocks = [];
    var at = 0;
    spec.groups.forEach(function (g) {
      for (var n = 0; n < g[0]; n++) {
        var data = words.slice(at, at + g[1]);
        at += g[1];
        blocks.push({ data: data, ec: reedSolomon(data, spec.ec) });
      }
    });
    var out = [];
    var longest = Math.max.apply(null, blocks.map(function (b) { return b.data.length; }));
    for (var i = 0; i < longest; i++) {
      blocks.forEach(function (b) { if (i < b.data.length) out.push(b.data[i]); });
    }
    for (var e = 0; e < spec.ec; e++) {
      blocks.forEach(function (b) { out.push(b.ec[e]); });
    }
    return out;
  }

  // ---------------------------------------------------------------- 그리기
  function Matrix(version) {
    this.version = version;
    this.size = 17 + version * 4;
    this.cells = [];
    this.fixed = [];
    for (var r = 0; r < this.size; r++) {
      this.cells.push(new Array(this.size).fill(false));
      this.fixed.push(new Array(this.size).fill(false));
    }
  }

  Matrix.prototype.set = function (r, c, dark) {
    this.cells[r][c] = dark;
    this.fixed[r][c] = true;
  };

  function finder(m, top, left) {
    for (var r = -1; r <= 7; r++) {
      for (var c = -1; c <= 7; c++) {
        var rr = top + r, cc = left + c;
        if (rr < 0 || cc < 0 || rr >= m.size || cc >= m.size) continue;
        var ring = Math.max(Math.abs(r - 3), Math.abs(c - 3));
        m.set(rr, cc, ring !== 2 && ring !== 4);
      }
    }
  }

  function bch(value, poly, polyBits) {
    var v = value << (polyBits - 1);
    for (var i = 31; i >= polyBits - 1; i--) {
      if ((v >>> i) & 1) v ^= poly << (i - (polyBits - 1));
    }
    return v;
  }

  function formatBits(mask) {
    var data = (EC_LEVEL_M << 3) | mask;
    return ((data << 10) | bch(data, 0x537, 11)) ^ 0x5412;
  }

  function versionBits(version) {
    return (version << 12) | bch(version, 0x1f25, 13);
  }

  function functionPatterns(m) {
    var n = m.size;
    finder(m, 0, 0);
    finder(m, 0, n - 7);
    finder(m, n - 7, 0);
    for (var i = 8; i < n - 8; i++) {
      m.set(6, i, i % 2 === 0);
      m.set(i, 6, i % 2 === 0);
    }
    var pos = ALIGN[m.version];
    pos.forEach(function (r) {
      pos.forEach(function (c) {
        if ((r === 6 && c === 6) || (r === 6 && c === n - 7) || (r === n - 7 && c === 6)) return;
        for (var dr = -2; dr <= 2; dr++) {
          for (var dc = -2; dc <= 2; dc++) {
            m.set(r + dr, c + dc, Math.max(Math.abs(dr), Math.abs(dc)) !== 1);
          }
        }
      });
    });
    m.set(n - 8, 8, true); // 늘 어두운 칸
    // 형식 정보 자리 예약 (값은 마스크를 고른 뒤)
    for (var k = 0; k < 9; k++) {
      if (!m.fixed[8][k]) m.set(8, k, false);
      if (!m.fixed[k][8]) m.set(k, 8, false);
    }
    for (var q = 0; q < 8; q++) {
      m.set(8, n - 1 - q, false);
      if (!m.fixed[n - 1 - q][8]) m.set(n - 1 - q, 8, false);
    }
    if (m.version >= 7) {
      var bits = versionBits(m.version);
      for (var b = 0; b < 18; b++) {
        var dark = ((bits >>> b) & 1) === 1;
        var a = Math.floor(b / 3), c2 = n - 11 + (b % 3);
        m.set(a, c2, dark);
        m.set(c2, a, dark);
      }
    }
  }

  function placeFormat(m, mask) {
    var n = m.size;
    var bits = formatBits(mask);
    function bit(i) { return ((bits >>> i) & 1) === 1; }
    // 왼쪽 위 둘레 — cells[행][열]
    for (var i = 0; i <= 5; i++) m.cells[i][8] = bit(i);
    m.cells[7][8] = bit(6);
    m.cells[8][8] = bit(7);
    m.cells[8][7] = bit(8);
    for (var j = 9; j < 15; j++) m.cells[8][14 - j] = bit(j);
    // 오른쪽 위 · 왼쪽 아래
    for (var k = 0; k < 8; k++) m.cells[8][n - 1 - k] = bit(k);
    for (var q = 8; q < 15; q++) m.cells[n - 15 + q][8] = bit(q);
    m.cells[n - 8][8] = true;
  }

  var MASKS = [
    function (r, c) { return (r + c) % 2 === 0; },
    function (r) { return r % 2 === 0; },
    function (r, c) { return c % 3 === 0; },
    function (r, c) { return (r + c) % 3 === 0; },
    function (r, c) { return (Math.floor(r / 2) + Math.floor(c / 3)) % 2 === 0; },
    function (r, c) { return ((r * c) % 2) + ((r * c) % 3) === 0; },
    function (r, c) { return (((r * c) % 2) + ((r * c) % 3)) % 2 === 0; },
    function (r, c) { return (((r + c) % 2) + ((r * c) % 3)) % 2 === 0; },
  ];

  function placeData(m, codewords) {
    var n = m.size;
    var bitIndex = 0;
    var total = codewords.length * 8;
    var upward = true;
    for (var right = n - 1; right >= 1; right -= 2) {
      if (right === 6) right = 5;
      for (var step = 0; step < n; step++) {
        var r = upward ? n - 1 - step : step;
        for (var dc = 0; dc < 2; dc++) {
          var c = right - dc;
          if (m.fixed[r][c]) continue;
          var dark = false;
          if (bitIndex < total) {
            dark = ((codewords[bitIndex >>> 3] >>> (7 - (bitIndex & 7))) & 1) === 1;
          }
          m.cells[r][c] = dark;
          bitIndex++;
        }
      }
      upward = !upward;
    }
  }

  function applyMask(m, mask) {
    var out = new Matrix(m.version);
    for (var r = 0; r < m.size; r++) {
      for (var c = 0; c < m.size; c++) {
        out.fixed[r][c] = m.fixed[r][c];
        out.cells[r][c] = m.fixed[r][c] ? m.cells[r][c] : m.cells[r][c] !== MASKS[mask](r, c);
      }
    }
    placeFormat(out, mask);
    return out;
  }

  function penalty(m) {
    var n = m.size, score = 0, r, c;
    function at(rr, cc) { return m.cells[rr][cc]; }
    // 규칙 1 — 같은 색 5칸 이상 줄
    for (var dir = 0; dir < 2; dir++) {
      for (r = 0; r < n; r++) {
        var run = 1;
        for (c = 1; c < n; c++) {
          var same = dir ? at(c, r) === at(c - 1, r) : at(r, c) === at(r, c - 1);
          if (same) {
            run++;
          } else {
            if (run >= 5) score += run - 2;
            run = 1;
          }
        }
        if (run >= 5) score += run - 2;
      }
    }
    // 규칙 2 — 2x2 같은 색
    for (r = 0; r < n - 1; r++) {
      for (c = 0; c < n - 1; c++) {
        var v = at(r, c);
        if (v === at(r, c + 1) && v === at(r + 1, c) && v === at(r + 1, c + 1)) score += 3;
      }
    }
    // 규칙 3 — 찾기 무늬 닮은꼴 1011101 + 앞뒤 밝은 4칸
    var pattern = [true, false, true, true, true, false, true, false, false, false, false];
    var reverse = pattern.slice().reverse();
    function matches(get, start, pat) {
      for (var i = 0; i < pat.length; i++) if (get(start + i) !== pat[i]) return false;
      return true;
    }
    for (r = 0; r < n; r++) {
      for (c = 0; c + 11 <= n; c++) {
        var row = function (i) { return at(r, i); };
        var col = function (i) { return at(i, r); };
        if (matches(row, c, pattern) || matches(row, c, reverse)) score += 40;
        if (matches(col, c, pattern) || matches(col, c, reverse)) score += 40;
      }
    }
    // 규칙 4 — 어두운 칸 비율
    var darkCount = 0;
    for (r = 0; r < n; r++) for (c = 0; c < n; c++) if (at(r, c)) darkCount++;
    var percent = (darkCount * 100) / (n * n);
    score += Math.floor(Math.abs(percent - 50) / 5) * 10;
    return score;
  }

  function encode(text, options) {
    var bytes = utf8(String(text));
    var version = pickVersion(bytes.length);
    var codewords = interleave(dataCodewords(bytes, version), version);
    var base = new Matrix(version);
    functionPatterns(base);
    placeData(base, codewords);
    var forced = options && typeof options.mask === "number" ? options.mask : null;
    var best = null, bestScore = Infinity, bestMask = 0;
    for (var mask = 0; mask < 8; mask++) {
      if (forced !== null && mask !== forced) continue;
      var candidate = applyMask(base, mask);
      var s = penalty(candidate);
      if (s < bestScore) {
        best = candidate;
        bestScore = s;
        bestMask = mask;
      }
    }
    return {
      version: version,
      mask: bestMask,
      size: best.size,
      dark: function (r, c) { return best.cells[r][c]; },
    };
  }

  function draw(canvas, text, options) {
    var opts = options || {};
    var qr = encode(text);
    var margin = opts.margin === undefined ? 4 : opts.margin;
    var scale = opts.scale || 6;
    var cells = qr.size + margin * 2;
    canvas.width = cells * scale;
    canvas.height = cells * scale;
    var ctx = canvas.getContext("2d");
    ctx.fillStyle = opts.light || "#FFFFFF";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.fillStyle = opts.dark || "#000000";
    for (var r = 0; r < qr.size; r++) {
      for (var c = 0; c < qr.size; c++) {
        if (qr.dark(r, c)) ctx.fillRect((c + margin) * scale, (r + margin) * scale, scale, scale);
      }
    }
    return qr;
  }

  var api = {
    encode: encode,
    draw: draw,
    // 아래는 검사용 (tests/test_qrcode.py)
    _reedSolomon: reedSolomon,
    _formatBits: formatBits,
    _versionBits: versionBits,
    _dataCodewords: dataCodewords,
  };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.FitsamQR = api;
})(typeof window !== "undefined" ? window : this);
