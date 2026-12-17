/**
 * DEMON-Workflow V2 · Character-Agnostic WebGL2 Deformable ArtMesh + Dynamic Anime Lighting Shader + GPU Particles
 * Strictly adheres to ARCHITECTURAL_BASELINE_PROTOCOL:
 * - Analytical Silhouette Rim-Light (Sobel alpha-gradient normal dot dynamic light direction)
 * - Character-theme-aware hair angel-ring sheen (`uHairSheenColor`), metallic/jewel glint, soft face bounce
 * - GPU premultiplied-alpha procedural Stardust / Rose Petal Particle System
 */

export class WebGL2MeshRenderer {
  constructor(canvas, logicalW, logicalH) {
    this.canvas = canvas;
    this.logicalW = logicalW;
    this.logicalH = logicalH;

    const gl = canvas.getContext("webgl2", {
      alpha: true,
      premultipliedAlpha: true,
      antialias: true,
      depth: false,
      stencil: false,
      powerPreference: "high-performance",
    });
    if (!gl) {
      throw new Error("WebGL2 不可用，请检查浏览器硬件加速设置。");
    }
    this.gl = gl;

    this.lightState = {
      lightPos: [920, 260],
      rimColor: [0.76, 0.88, 1.0],
      counterRimColor: [1.0, 0.84, 0.48],
      hairSheenColor: [0.92, 0.96, 1.0],
      ambientTint: [1.0, 1.0, 1.0],
      rimIntensity: 0.72,
      sheenIntensity: 0.58,
      beatGlow: 0.0,
      magicWaveY: -400.0,
      magicWaveStrength: 0.0,
      time: 0.0,
    };

    this.initPrograms();
    this.initParticleBuffers(180);
  }

  compileShader(type, src) {
    const gl = this.gl;
    const sh = gl.createShader(type);
    gl.shaderSource(sh, src);
    gl.compileShader(sh);
    if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) {
      const log = gl.getShaderInfoLog(sh);
      gl.deleteShader(sh);
      throw new Error("Shader compile error: " + log);
    }
    return sh;
  }

  linkProgram(vsSrc, fsSrc) {
    const gl = this.gl;
    const vs = this.compileShader(gl.VERTEX_SHADER, vsSrc);
    const fs = this.compileShader(gl.FRAGMENT_SHADER, fsSrc);
    const prog = gl.createProgram();
    gl.attachShader(prog, vs);
    gl.attachShader(prog, fs);
    gl.linkProgram(prog);
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) {
      const log = gl.getProgramInfoLog(prog);
      throw new Error("Program link error: " + log);
    }
    gl.deleteShader(vs);
    gl.deleteShader(fs);
    return prog;
  }

  initPrograms() {
    const gl = this.gl;

    const vsTex = `#version 300 es
      precision highp float;
      in vec2 aPos;
      in vec2 aUv;
      uniform vec2 uLogicalSize;
      uniform vec2 uGlobalOffset;
      out vec2 vUv;
      out vec2 vLogicalPos;
      void main() {
        vec2 p = aPos + uGlobalOffset;
        vec2 ndc = vec2(
          (p.x / uLogicalSize.x) * 2.0 - 1.0,
          1.0 - (p.y / uLogicalSize.y) * 2.0
        );
        gl_Position = vec4(ndc, 0.0, 1.0);
        vUv = aUv;
        vLogicalPos = p;
      }
    `;

    const fsTex = `#version 300 es
      precision highp float;
      in vec2 vUv;
      in vec2 vLogicalPos;

      uniform sampler2D uTex;
      uniform vec2 uTexelSize;
      uniform float uOpacity;
      uniform int uMatType; // 0=face/ears, 1=hair, 2=body/accessories/jewels

      uniform vec2 uLightPos;
      uniform vec3 uRimColor;
      uniform vec3 uCounterRimColor;
      uniform vec3 uHairSheenColor;
      uniform vec3 uAmbientTint;
      uniform float uRimIntensity;
      uniform float uSheenIntensity;
      uniform float uBeatGlow;
      uniform float uMagicWaveY;
      uniform float uMagicWaveStrength;
      uniform float uTime;

      out vec4 outColor;

      float lum(vec3 c) {
        return dot(c, vec3(0.299, 0.587, 0.114));
      }

      void main() {
        vec4 tex = texture(uTex, vUv);
        float a = tex.a;
        if (a < 0.004) discard;
        if (uMatType == 3) {
          outColor = vec4(tex.rgb * uOpacity, a * uOpacity);
          return;
        }

        vec3 rgb = tex.rgb / max(a, 0.004);
        rgb *= uAmbientTint;

        vec2 stepA = uTexelSize * 2.5;
        float aL = texture(uTex, vUv + vec2(-stepA.x, 0.0)).a;
        float aR = texture(uTex, vUv + vec2( stepA.x, 0.0)).a;
        float aU = texture(uTex, vUv + vec2(0.0, -stepA.y)).a;
        float aD = texture(uTex, vUv + vec2(0.0,  stepA.y)).a;
        float aUL = texture(uTex, vUv + vec2(-stepA.x, -stepA.y)).a;
        float aUR = texture(uTex, vUv + vec2( stepA.x, -stepA.y)).a;
        float aDL = texture(uTex, vUv + vec2(-stepA.x,  stepA.y)).a;
        float aDR = texture(uTex, vUv + vec2( stepA.x,  stepA.y)).a;

        vec2 grad = vec2(
          (aL - aR) * 2.0 + (aUL - aUR) + (aDL - aDR),
          (aU - aD) * 2.0 + (aUL - aDL) + (aUR - aDR)
        );
        float gradLen = length(grad);
        float edgeMask = smoothstep(0.20, 1.85, gradLen) * smoothstep(0.14, 0.72, a);
        vec2 edgeN = gradLen > 0.001 ? (grad / gradLen) : vec2(0.0, -1.0);

        vec2 toLight = uLightPos - vLogicalPos;
        float distLight = length(toLight);
        vec2 L = distLight > 1.0 ? (toLight / distLight) : vec2(0.5, -0.86);
        float lightFalloff = clamp(1.22 - distLight / 1950.0, 0.35, 1.06);

        float keyFacing = pow(max(0.0, dot(edgeN, L)), 1.6);
        float counterFacing = pow(max(0.0, dot(edgeN, -L)), 2.2);

        float matRimScale = (uMatType == 0) ? 0.30 : ((uMatType == 1) ? 1.05 : 0.78);
        float rimGain = uRimIntensity * matRimScale * (1.0 + uBeatGlow * 0.55);
        vec3 rimAdd = (uRimColor * keyFacing * lightFalloff * 0.78 + uCounterRimColor * counterFacing * 0.32) * edgeMask * rimGain;

        float softGrad = clamp(dot(normalize(vLogicalPos - vec2(640.0, 720.0) + 0.001), L) * 0.5 + 0.5, 0.0, 1.0);
        rgb += uRimColor * (softGrad * 0.028 * uRimIntensity * lightFalloff);

        if (uSheenIntensity > 0.01) {
          float cLum = lum(rgb);
          float maxC = max(rgb.r, max(rgb.g, rgb.b));
          float minC = min(rgb.r, min(rgb.g, rgb.b));
          float sat = maxC - minC;

          if (uMatType == 1) {
            float bandY = 300.0 + L.y * 48.0 + sin(vLogicalPos.x * 0.018 + uTime * 1.4) * 16.0;
            float ring1 = exp(-pow((vLogicalPos.y - bandY) / 48.0, 2.0));
            float bandY2 = 720.0 + L.x * 65.0 + cos(vLogicalPos.x * 0.012 - uTime * 1.1) * 28.0;
            float ring2 = exp(-pow((vLogicalPos.y - bandY2) / 92.0, 2.0)) * 0.42;
            float hairBright = smoothstep(0.38, 0.85, cLum);
            vec3 sheenCol = mix(uHairSheenColor, uRimColor * 0.5 + vec3(0.55), 0.30);
            rgb += sheenCol * (ring1 + ring2) * hairBright * 0.20 * uSheenIntensity * (1.0 + uBeatGlow * 0.4);
          } else if (uMatType == 2) {
            float isGold = smoothstep(0.14, 0.40, rgb.r - rgb.b) * smoothstep(0.42, 0.78, rgb.g);
            float isRuby = smoothstep(0.18, 0.44, rgb.r - rgb.g) * smoothstep(0.28, 0.65, rgb.r);
            float isBlueGem = smoothstep(0.18, 0.45, rgb.b - rgb.r) * smoothstep(0.35, 0.72, rgb.b);
            float sweep = pow(max(0.0, sin((vLogicalPos.x * 0.012 + vLogicalPos.y * 0.008) - uTime * 2.0 + L.x * 2.0)), 6.0);
            float pulse = 0.65 + 0.35 * sin(uTime * 3.2) + uBeatGlow * 0.65;
            rgb += vec3(1.0, 0.92, 0.66) * isGold * (0.14 + 0.34 * sweep) * uSheenIntensity * lightFalloff;
            rgb += vec3(1.0, 0.45, 0.55) * isRuby * (0.20 * pulse + 0.36 * sweep) * uSheenIntensity;
            rgb += vec3(0.55, 0.88, 1.0) * isBlueGem * (0.24 * pulse + 0.36 * sweep) * uSheenIntensity;
          }
        }

        if (uMagicWaveStrength > 0.005) {
          float dyW = abs(vLogicalPos.y - uMagicWaveY);
          float band = exp(-pow(dyW / 58.0, 2.0)) * uMagicWaveStrength;
          vec3 waveCol = mix(uRimColor, uCounterRimColor, clamp((1620.0 - vLogicalPos.y) / 1500.0, 0.0, 1.0));
          rgb += waveCol * band * (0.24 + edgeMask * 0.80);
        }

        rgb = clamp(rgb + rimAdd, 0.0, 1.28);
        float finalA = a * uOpacity;
        outColor = vec4(rgb * finalA, finalA);
      }
    `;

    this.texProg = this.linkProgram(vsTex, fsTex);
    this.uLogicalSize = gl.getUniformLocation(this.texProg, "uLogicalSize");
    this.uGlobalOffset = gl.getUniformLocation(this.texProg, "uGlobalOffset");
    this.uTex = gl.getUniformLocation(this.texProg, "uTex");
    this.uTexelSize = gl.getUniformLocation(this.texProg, "uTexelSize");
    this.uOpacity = gl.getUniformLocation(this.texProg, "uOpacity");
    this.uMatType = gl.getUniformLocation(this.texProg, "uMatType");
    this.uLightPos = gl.getUniformLocation(this.texProg, "uLightPos");
    this.uRimColor = gl.getUniformLocation(this.texProg, "uRimColor");
    this.uCounterRimColor = gl.getUniformLocation(this.texProg, "uCounterRimColor");
    this.uHairSheenColor = gl.getUniformLocation(this.texProg, "uHairSheenColor");
    this.uAmbientTint = gl.getUniformLocation(this.texProg, "uAmbientTint");
    this.uRimIntensity = gl.getUniformLocation(this.texProg, "uRimIntensity");
    this.uSheenIntensity = gl.getUniformLocation(this.texProg, "uSheenIntensity");
    this.uBeatGlow = gl.getUniformLocation(this.texProg, "uBeatGlow");
    this.uMagicWaveY = gl.getUniformLocation(this.texProg, "uMagicWaveY");
    this.uMagicWaveStrength = gl.getUniformLocation(this.texProg, "uMagicWaveStrength");
    this.uTime = gl.getUniformLocation(this.texProg, "uTime");
    this.aPosLoc = gl.getAttribLocation(this.texProg, "aPos");
    this.aUvLoc = gl.getAttribLocation(this.texProg, "aUv");

    const vsWire = `#version 300 es
      precision highp float;
      in vec2 aPos;
      uniform vec2 uLogicalSize;
      uniform vec2 uGlobalOffset;
      void main() {
        vec2 p = aPos + uGlobalOffset;
        vec2 ndc = vec2((p.x / uLogicalSize.x) * 2.0 - 1.0, 1.0 - (p.y / uLogicalSize.y) * 2.0);
        gl_Position = vec4(ndc, 0.0, 1.0);
      }
    `;
    const fsWire = `#version 300 es
      precision highp float;
      uniform vec4 uColor;
      out vec4 outColor;
      void main() { outColor = uColor; }
    `;
    this.wireProg = this.linkProgram(vsWire, fsWire);
    this.wLogicalSize = gl.getUniformLocation(this.wireProg, "uLogicalSize");
    this.wGlobalOffset = gl.getUniformLocation(this.wireProg, "uGlobalOffset");
    this.wColor = gl.getUniformLocation(this.wireProg, "uColor");
    this.wPosLoc = gl.getAttribLocation(this.wireProg, "aPos");

    const vsPart = `#version 300 es
      precision highp float;
      in vec2 aPos;
      in float aSize;
      in float aRot;
      in float aKind;
      in vec4 aColor;
      uniform vec2 uLogicalSize;
      uniform vec2 uGlobalOffset;
      uniform float uPixelScale;
      out float vRot;
      out float vKind;
      out vec4 vColor;
      void main() {
        vec2 p = aPos + uGlobalOffset;
        vec2 ndc = vec2((p.x / uLogicalSize.x) * 2.0 - 1.0, 1.0 - (p.y / uLogicalSize.y) * 2.0);
        gl_Position = vec4(ndc, 0.0, 1.0);
        gl_PointSize = max(2.0, aSize * uPixelScale);
        vRot = aRot;
        vKind = aKind;
        vColor = aColor;
      }
    `;
    const fsPart = `#version 300 es
      precision highp float;
      in float vRot;
      in float vKind;
      in vec4 vColor;
      out vec4 outColor;
      void main() {
        vec2 uv = gl_PointCoord * 2.0 - 1.0;
        float c = cos(vRot);
        float s = sin(vRot);
        vec2 p = vec2(uv.x * c - uv.y * s, uv.x * s + uv.y * c);
        float alpha = 0.0;
        vec3 col = vColor.rgb;
        if (vKind < 0.5) {
          float r = length(p);
          alpha = exp(-r * r * 3.6) * smoothstep(1.0, 0.2, r);
        } else if (vKind < 1.5) {
          vec2 q = vec2(p.x * 1.45, p.y * 0.95 + 0.08 * p.x * p.x);
          float r = length(q);
          float notch = smoothstep(-0.55, 0.45, p.y + abs(p.x) * 0.35);
          alpha = smoothstep(0.82, 0.52, r) * (0.45 + 0.55 * notch);
          col *= (0.72 + 0.38 * smoothstep(-0.7, 0.6, -p.y));
        } else {
          float d1 = abs(p.x) * 4.5 + abs(p.y) * 1.1;
          float d2 = abs(p.y) * 4.5 + abs(p.x) * 1.1;
          float star = max(smoothstep(1.0, 0.08, d1), smoothstep(1.0, 0.08, d2));
          float core = exp(-dot(p, p) * 6.5);
          alpha = clamp(star * 0.85 + core, 0.0, 1.0);
          col = mix(col, vec3(1.0, 0.98, 0.94), core * 0.65);
        }
        float a = alpha * vColor.a;
        if (a < 0.004) discard;
        outColor = vec4(col * a, a);
      }
    `;
    this.partProg = this.linkProgram(vsPart, fsPart);
    this.pLogicalSize = gl.getUniformLocation(this.partProg, "uLogicalSize");
    this.pGlobalOffset = gl.getUniformLocation(this.partProg, "uGlobalOffset");
    this.pPixelScale = gl.getUniformLocation(this.partProg, "uPixelScale");
  }

  initParticleBuffers(maxParticles) {
    const gl = this.gl;
    this.maxParticles = maxParticles;
    this.partStrideFloats = 9;
    this.partData = new Float32Array(maxParticles * this.partStrideFloats);
    this.partVao = gl.createVertexArray();
    gl.bindVertexArray(this.partVao);
    this.partBuf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, this.partBuf);
    gl.bufferData(gl.ARRAY_BUFFER, this.partData.byteLength, gl.DYNAMIC_DRAW);
    const stride = this.partStrideFloats * 4;
    const bindAttr = (name, size, offsetFloats) => {
      const loc = gl.getAttribLocation(this.partProg, name);
      if (loc >= 0) {
        gl.enableVertexAttribArray(loc);
        gl.vertexAttribPointer(loc, size, gl.FLOAT, false, stride, offsetFloats * 4);
      }
    };
    bindAttr("aPos", 2, 0);
    bindAttr("aSize", 1, 2);
    bindAttr("aRot", 1, 3);
    bindAttr("aKind", 1, 4);
    bindAttr("aColor", 4, 5);
    gl.bindVertexArray(null);
  }

  createTexture(source, generateMipmaps = true) {
    const gl = this.gl;
    const tex = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, tex);
    gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true);
    gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, source);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    if (generateMipmaps) {
      gl.generateMipmap(gl.TEXTURE_2D);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
    } else {
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    }
    gl.bindTexture(gl.TEXTURE_2D, null);
    tex._width = source.width || this.logicalW;
    tex._height = source.height || this.logicalH;
    return tex;
  }

  updateTexture(tex, source) {
    const gl = this.gl;
    gl.bindTexture(gl.TEXTURE_2D, tex);
    gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true);
    gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, gl.RGBA, gl.UNSIGNED_BYTE, source);
    gl.bindTexture(gl.TEXTURE_2D, null);
  }

  destroyTexture(tex) {
    if (tex) this.gl.deleteTexture(tex);
  }

  createMesh({ texture, x0, y0, w, h, cols = 14, rows = 18, uvRect = [0, 0, 1, 1], matType = 2, wireColor = [0.2, 0.95, 0.7, 0.45] }) {
    const gl = this.gl;
    const vertCount = (cols + 1) * (rows + 1);
    const restPos = new Float32Array(vertCount * 2);
    const curPos = new Float32Array(vertCount * 2);
    const uvs = new Float32Array(vertCount * 2);

    const [u0, v0, u1, v1] = uvRect;
    let p = 0;
    for (let r = 0; r <= rows; r++) {
      const ty = r / rows;
      const py = y0 + ty * h;
      const tv = v0 + ty * (v1 - v0);
      for (let c = 0; c <= cols; c++) {
        const tx = c / cols;
        const px = x0 + tx * w;
        const tu = u0 + tx * (u1 - u0);
        restPos[p] = px; restPos[p + 1] = py;
        curPos[p] = px;  curPos[p + 1] = py;
        uvs[p] = tu;     uvs[p + 1] = tv;
        p += 2;
      }
    }

    const triIndices = new Uint16Array(cols * rows * 6);
    const lineIndices = new Uint16Array(cols * rows * 10);
    let ti = 0, li = 0;
    const stride = cols + 1;
    for (let r = 0; r < rows; r++) {
      for (let c = 0; c < cols; c++) {
        const a = r * stride + c, b = a + 1, d = a + stride, e = d + 1;
        if ((r + c) % 2 === 0) {
          triIndices[ti++] = a; triIndices[ti++] = b; triIndices[ti++] = e;
          triIndices[ti++] = a; triIndices[ti++] = e; triIndices[ti++] = d;
          lineIndices[li++] = a; lineIndices[li++] = e;
        } else {
          triIndices[ti++] = a; triIndices[ti++] = b; triIndices[ti++] = d;
          triIndices[ti++] = b; triIndices[ti++] = e; triIndices[ti++] = d;
          lineIndices[li++] = b; lineIndices[li++] = d;
        }
        lineIndices[li++] = a; lineIndices[li++] = b;
        lineIndices[li++] = a; lineIndices[li++] = d;
        lineIndices[li++] = b; lineIndices[li++] = e;
        lineIndices[li++] = d; lineIndices[li++] = e;
      }
    }

    const vao = gl.createVertexArray();
    gl.bindVertexArray(vao);
    const posBuf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, posBuf);
    gl.bufferData(gl.ARRAY_BUFFER, curPos, gl.DYNAMIC_DRAW);
    gl.enableVertexAttribArray(this.aPosLoc);
    gl.vertexAttribPointer(this.aPosLoc, 2, gl.FLOAT, false, 0, 0);

    const uvBuf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, uvBuf);
    gl.bufferData(gl.ARRAY_BUFFER, uvs, gl.STATIC_DRAW);
    gl.enableVertexAttribArray(this.aUvLoc);
    gl.vertexAttribPointer(this.aUvLoc, 2, gl.FLOAT, false, 0, 0);

    const ebo = gl.createBuffer();
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, ebo);
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, triIndices, gl.STATIC_DRAW);

    const wireVao = gl.createVertexArray();
    gl.bindVertexArray(wireVao);
    gl.bindBuffer(gl.ARRAY_BUFFER, posBuf);
    gl.enableVertexAttribArray(this.wPosLoc);
    gl.vertexAttribPointer(this.wPosLoc, 2, gl.FLOAT, false, 0, 0);
    const wireEbo = gl.createBuffer();
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, wireEbo);
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, lineIndices, gl.STATIC_DRAW);
    gl.bindVertexArray(null);

    return {
      texture,
      texelSize: [1.0 / (texture._width || this.logicalW), 1.0 / (texture._height || this.logicalH)],
      matType, x0, y0, w, h, cols, rows, vertCount,
      restPos, curPos, posBuf, vao, wireVao,
      triCount: triIndices.length, wireCount: lineIndices.length, wireColor,
    };
  }

  setLighting(partial) {
    Object.assign(this.lightState, partial);
  }

  beginFrame(offsetX = 0, offsetY = 0) {
    const gl = this.gl;
    gl.viewport(0, 0, this.canvas.width, this.canvas.height);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    this.offsetX = offsetX;
    this.offsetY = offsetY;
  }

  uploadMeshPositions(mesh) {
    const gl = this.gl;
    gl.bindBuffer(gl.ARRAY_BUFFER, mesh.posBuf);
    gl.bufferSubData(gl.ARRAY_BUFFER, 0, mesh.curPos);
  }

  drawMesh(mesh, opacity = 1.0) {
    const gl = this.gl;
    const ls = this.lightState;
    this.uploadMeshPositions(mesh);
    gl.useProgram(this.texProg);
    gl.uniform2f(this.uLogicalSize, this.logicalW, this.logicalH);
    gl.uniform2f(this.uGlobalOffset, this.offsetX, this.offsetY);
    gl.uniform2f(this.uTexelSize, mesh.texelSize[0], mesh.texelSize[1]);
    gl.uniform1f(this.uOpacity, opacity);
    gl.uniform1i(this.uMatType, mesh.matType);
    gl.uniform2f(this.uLightPos, ls.lightPos[0], ls.lightPos[1]);
    gl.uniform3f(this.uRimColor, ls.rimColor[0], ls.rimColor[1], ls.rimColor[2]);
    gl.uniform3f(this.uCounterRimColor, ls.counterRimColor[0], ls.counterRimColor[1], ls.counterRimColor[2]);
    gl.uniform3f(this.uHairSheenColor, ls.hairSheenColor[0], ls.hairSheenColor[1], ls.hairSheenColor[2]);
    gl.uniform3f(this.uAmbientTint, ls.ambientTint[0], ls.ambientTint[1], ls.ambientTint[2]);
    gl.uniform1f(this.uRimIntensity, ls.rimIntensity);
    gl.uniform1f(this.uSheenIntensity, ls.sheenIntensity);
    gl.uniform1f(this.uBeatGlow, ls.beatGlow);
    gl.uniform1f(this.uMagicWaveY, ls.magicWaveY);
    gl.uniform1f(this.uMagicWaveStrength, ls.magicWaveStrength);
    gl.uniform1f(this.uTime, ls.time);

    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, mesh.texture);
    gl.uniform1i(this.uTex, 0);
    gl.bindVertexArray(mesh.vao);
    gl.drawElements(gl.TRIANGLES, mesh.triCount, gl.UNSIGNED_SHORT, 0);
    gl.bindVertexArray(null);
  }

  drawParticles(particles) {
    if (!particles || particles.length === 0) return;
    const gl = this.gl;
    const count = Math.min(particles.length, this.maxParticles);
    const data = this.partData;
    const S = this.partStrideFloats;
    for (let i = 0; i < count; i++) {
      const p = particles[i];
      const o = i * S;
      data[o] = p.x; data[o + 1] = p.y; data[o + 2] = p.size;
      data[o + 3] = p.rot; data[o + 4] = p.kind;
      data[o + 5] = p.r; data[o + 6] = p.g; data[o + 7] = p.b; data[o + 8] = p.a;
    }
    gl.useProgram(this.partProg);
    gl.uniform2f(this.pLogicalSize, this.logicalW, this.logicalH);
    gl.uniform2f(this.pGlobalOffset, this.offsetX, this.offsetY);
    gl.uniform1f(this.pPixelScale, this.canvas.height / this.logicalH);
    gl.bindVertexArray(this.partVao);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.partBuf);
    gl.bufferSubData(gl.ARRAY_BUFFER, 0, data.subarray(0, count * S));
    gl.drawArrays(gl.POINTS, 0, count);
    gl.bindVertexArray(null);
  }

  drawWireframe(mesh) {
    const gl = this.gl;
    gl.useProgram(this.wireProg);
    gl.uniform2f(this.wLogicalSize, this.logicalW, this.logicalH);
    gl.uniform2f(this.wGlobalOffset, this.offsetX, this.offsetY);
    const [r, g, b, a] = mesh.wireColor;
    gl.uniform4f(this.wColor, r * a, g * a, b * a, a);
    gl.bindVertexArray(mesh.wireVao);
    gl.drawElements(gl.LINES, mesh.wireCount, gl.UNSIGNED_SHORT, 0);
    gl.bindVertexArray(null);
  }
}
