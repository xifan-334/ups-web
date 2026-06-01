/**
 * PDF.js Viewer — 替代 iframe 的 PDF 预览组件
 *
 * 依赖: PDF.js CDN (https://cdnjs.cloudflare.com/ajax/libs/pdf.js/)
 * 用法:
 *   const viewer = new PdfViewer('#container', { url: '/path/to/file.pdf' });
 *   viewer.load();          // 开始加载
 *   viewer.destroy();       // 清理
 *
 * HTML 结构:
 *   <div id="container" style="position:relative;width:100%;height:600px;">
 *     <!-- viewer 自动渲染内部结构 -->
 *   </div>
 */
(function () {
  'use strict';

  // ---------- PDF.js CDN 配置 ----------
  const PDFJS_CDN = 'https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174/pdf.min.js';
  const PDFJS_WORKER = 'https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174/pdf.worker.min.js';

  let pdfjsLib = null;

  /** 异步加载 PDF.js */
  function loadPdfJs() {
    if (pdfjsLib) return Promise.resolve(pdfjsLib);
    return new Promise(function (resolve, reject) {
      var script = document.createElement('script');
      script.src = PDFJS_CDN;
      script.onload = function () {
        pdfjsLib = window['pdfjs-dist/build/pdf'] || window.pdfjsLib;
        if (!pdfjsLib && window.pdfjsLib) pdfjsLib = window.pdfjsLib;
        if (!pdfjsLib && window['pdfjs-dist']) pdfjsLib = window['pdfjs-dist'];
        // 最后一个 fallback：从全局找
        if (!pdfjsLib) {
          // 遍历 window 找 pdfjs
          for (var k in window) {
            if (window[k] && window[k].version && window[k].getDocument) {
              pdfjsLib = window[k];
              break;
            }
          }
        }
        if (!pdfjsLib) {
          reject(new Error('PDF.js 加载失败'));
          return;
        }
        pdfjsLib.GlobalWorkerOptions.workerSrc = PDFJS_WORKER;
        resolve(pdfjsLib);
      };
      script.onerror = function () {
        reject(new Error('PDF.js CDN 加载失败'));
      };
      document.head.appendChild(script);
    });
  }

  // ---------- 默认选项 ----------
  var DEFAULTS = {
    url: '',
    scale: 1.2,             // 初始缩放
    minScale: 0.5,
    maxScale: 3.0,
    scaleStep: 0.2,
    fitWidth: false,         // 首次加载是否自适应宽度
    showToolbar: true,
    pageMode: 'single',      // 'single' | 'scroll'
  };

  // ---------- PdfViewer 构造函数 ----------
  function PdfViewer(containerOrSelector, options) {
    // 解析容器
    if (typeof containerOrSelector === 'string') {
      this.container = document.querySelector(containerOrSelector);
    } else if (containerOrSelector instanceof HTMLElement) {
      this.container = containerOrSelector;
    } else {
      throw new Error('PdfViewer: 需要传入容器元素或 CSS 选择器');
    }
    if (!this.container) {
      throw new Error('PdfViewer: 未找到容器: ' + containerOrSelector);
    }

    this.options = {};
    for (var k in DEFAULTS) this.options[k] = DEFAULTS[k];
    if (options) {
      for (var k2 in options) this.options[k2] = options[k2];
    }

    this._pdfDoc = null;       // PDFDocumentProxy
    this._currentPage = 1;
    this._scale = this.options.scale;
    this._loading = false;
    this._destroyed = false;
    this._canvas = null;
    this._ctx = null;

    // 构建 DOM
    if (this.options.showToolbar) {
      this._buildToolbar();
    }
    this._buildViewport();

    // 如果提供了 url，直接加载
    if (this.options.url) {
      var self = this;
      this.load().catch(function (err) {
        self._showError('加载失败: ' + err.message);
      });
    }
  }

  // ---------- 构建工具栏 ----------
  PdfViewer.prototype._buildToolbar = function () {
    var toolbar = document.createElement('div');
    toolbar.className = 'pdfjs-toolbar';
    toolbar.innerHTML =
      '<div class="pdfjs-toolbar-group">' +
        '<button class="pdfjs-btn" data-action="prev" title="上一页">&lsaquo;</button>' +
        '<span class="pdfjs-page-info">' +
          '<input type="number" class="pdfjs-page-input" value="1" min="1" step="1">' +
          ' / <span class="pdfjs-total-pages">-</span>' +
        '</span>' +
        '<button class="pdfjs-btn" data-action="next" title="下一页">&rsaquo;</button>' +
      '</div>' +
      '<div class="pdfjs-toolbar-group">' +
        '<button class="pdfjs-btn" data-action="zoom-out" title="缩小">&#8722;</button>' +
        '<span class="pdfjs-zoom-level">100%</span>' +
        '<button class="pdfjs-btn" data-action="zoom-in" title="放大">&#43;</button>' +
        '<button class="pdfjs-btn" data-action="fit-width" title="适合宽度">&#8596;</button>' +
      '</div>' +
      '<div class="pdfjs-toolbar-group pdfjs-toolbar-right">' +
        '<button class="pdfjs-btn" data-action="download" title="下载 PDF">&#8615;</button>' +
      '</div>';

    var self = this;
    toolbar.addEventListener('click', function (e) {
      var btn = e.target.closest('[data-action]');
      if (!btn) return;
      var action = btn.getAttribute('data-action');
      self._handleAction(action);
    });

    // 页码输入
    var input = toolbar.querySelector('.pdfjs-page-input');
    input.addEventListener('change', function () {
      var page = parseInt(this.value, 10);
      if (isNaN(page) || page < 1) page = 1;
      if (self._pdfDoc && page > self._pdfDoc.numPages) page = self._pdfDoc.numPages;
      self._currentPage = page;
      this.value = page;
      self._renderPage(page);
    });

    this.container.appendChild(toolbar);
    this._toolbar = toolbar;
  };

  // ---------- 构建视口 ----------
  PdfViewer.prototype._buildViewport = function () {
    var wrapper = document.createElement('div');
    wrapper.className = 'pdfjs-viewport';

    var canvas = document.createElement('canvas');
    canvas.className = 'pdfjs-canvas';
    wrapper.appendChild(canvas);

    var loading = document.createElement('div');
    loading.className = 'pdfjs-loading';
    loading.innerHTML = '<div class="spinner-border spinner-border-sm text-primary me-2"></div>加载中…';
    loading.style.display = 'none';
    wrapper.appendChild(loading);

    var errorEl = document.createElement('div');
    errorEl.className = 'pdfjs-error';
    errorEl.style.display = 'none';
    wrapper.appendChild(errorEl);

    this.container.appendChild(wrapper);
    this._wrapper = wrapper;
    this._canvas = canvas;
    this._ctx = canvas.getContext('2d');
    this._loadingEl = loading;
    this._errorEl = errorEl;
  };

  // ---------- 动作处理 ----------
  PdfViewer.prototype._handleAction = function (action) {
    switch (action) {
      case 'prev':
        if (this._currentPage > 1) {
          this._currentPage--;
          this._renderPage(this._currentPage);
          this._syncToolbar();
        }
        break;
      case 'next':
        if (this._pdfDoc && this._currentPage < this._pdfDoc.numPages) {
          this._currentPage++;
          this._renderPage(this._currentPage);
          this._syncToolbar();
        }
        break;
      case 'zoom-in':
        this._scale = Math.min(this.options.maxScale, +(this._scale + this.options.scaleStep).toFixed(2));
        this._updateZoomDisplay();
        if (this._pdfDoc) this._renderPage(this._currentPage);
        break;
      case 'zoom-out':
        this._scale = Math.max(this.options.minScale, +(this._scale - this.options.scaleStep).toFixed(2));
        this._updateZoomDisplay();
        if (this._pdfDoc) this._renderPage(this._currentPage);
        break;
      case 'fit-width':
        this._fitToWidth();
        break;
      case 'download':
        if (this.options.url) {
          var a = document.createElement('a');
          a.href = this.options.url;
          a.download = '';
          a.target = '_blank';
          a.click();
        }
        break;
    }
  };

  // ---------- 自适应宽度 ----------
  PdfViewer.prototype._fitToWidth = function () {
    if (!this._pdfDoc) return;
    var wrapperWidth = this._wrapper.clientWidth - 4; // 减去 padding
    // 获取第一页的 viewport 来推算比例
    var self = this;
    this._pdfDoc.getPage(1).then(function (page) {
      var origViewport = page.getViewport({ scale: 1 });
      var fitScale = wrapperWidth / origViewport.width;
      self._scale = Math.max(self.options.minScale, Math.min(self.options.maxScale, +(fitScale).toFixed(2)));
      self._updateZoomDisplay();
      self._renderPage(self._currentPage);
    }).catch(function () {
      // fallback: 用当前 canvas 比例估算
      if (self._canvas.width > 0) {
        var s = wrapperWidth / self._canvas.width;
        self._scale = Math.max(self.options.minScale, Math.min(self.options.maxScale, +(self._scale * s).toFixed(2)));
        self._updateZoomDisplay();
        self._renderPage(self._currentPage);
      }
    });
  };

  // ---------- 更新缩放显示 ----------
  PdfViewer.prototype._updateZoomDisplay = function () {
    var el = this._toolbar && this._toolbar.querySelector('.pdfjs-zoom-level');
    if (el) el.textContent = Math.round(this._scale * 100) + '%';
  };

  // ---------- 同步工具栏状态 ----------
  PdfViewer.prototype._syncToolbar = function () {
    if (!this._toolbar) return;
    var input = this._toolbar.querySelector('.pdfjs-page-input');
    var totalEl = this._toolbar.querySelector('.pdfjs-total-pages');
    if (input) input.value = this._currentPage;
    if (totalEl && this._pdfDoc) totalEl.textContent = this._pdfDoc.numPages;
    this._updateZoomDisplay();
  };

  // ---------- 加载 PDF ----------
  PdfViewer.prototype.load = function (url) {
    if (url) this.options.url = url;
    if (!this.options.url) return Promise.reject(new Error('未指定 PDF URL'));

    if (this._destroyed) return Promise.reject(new Error('Viewer 已销毁'));

    var self = this;
    self._showLoading(true);
    self._showError(null);

    return loadPdfJs().then(function (pdfjs) {
      if (self._destroyed) throw new Error('Viewer 已销毁');
      return pdfjs.getDocument(self.options.url).promise;
    }).then(function (pdfDoc) {
      if (self._destroyed) throw new Error('Viewer 已销毁');
      self._pdfDoc = pdfDoc;
      self._currentPage = 1;
      self._syncToolbar();

      // 首次加载自适应宽度
      if (self.options.fitWidth) {
        return self._fitToWidthPromise().then(function () {
          self._showLoading(false);
        });
      } else {
        return self._renderPage(1).then(function () {
          self._showLoading(false);
        });
      }
    }).catch(function (err) {
      self._showLoading(false);
      self._showError('PDF 加载失败: ' + (err.message || String(err)));
      throw err;
    });
  };

  // ---------- fitToWidth 的 Promise 封装 ----------
  PdfViewer.prototype._fitToWidthPromise = function () {
    var self = this;
    return new Promise(function (resolve) {
      self._fitToWidth();
      // 给一个微任务让渲染启动
      setTimeout(resolve, 50);
    });
  };

  // ---------- 渲染指定页面 ----------
  PdfViewer.prototype._renderPage = function (pageNum) {
    if (!this._pdfDoc) return Promise.resolve();
    if (this._destroyed) return Promise.resolve();

    var self = this;
    self._showLoading(true);

    return this._pdfDoc.getPage(pageNum).then(function (page) {
      if (self._destroyed) return;

      var viewport = page.getViewport({ scale: self._scale });
      var canvas = self._canvas;
      var ctx = self._ctx;

      // 设置 canvas 尺寸（设备像素对齐）
      var dpr = window.devicePixelRatio || 1;
      canvas.width = viewport.width * dpr;
      canvas.height = viewport.height * dpr;
      canvas.style.width = viewport.width + 'px';
      canvas.style.height = viewport.height + 'px';
      ctx.scale(dpr, dpr);

      // 渲染
      var renderTask = page.render({
        canvasContext: ctx,
        viewport: viewport
      });

      return renderTask.promise;
    }).then(function () {
      if (!self._destroyed) self._showLoading(false);
    }).catch(function (err) {
      if (!self._destroyed) {
        self._showLoading(false);
        console.error('PDF.js 渲染错误:', err);
      }
    });
  };

  // ---------- 显示/隐藏加载 ----------
  PdfViewer.prototype._showLoading = function (show) {
    if (this._loadingEl) {
      this._loadingEl.style.display = show ? 'flex' : 'none';
    }
  };

  // ---------- 显示错误 ----------
  PdfViewer.prototype._showError = function (msg) {
    if (!this._errorEl) return;
    if (msg) {
      this._errorEl.textContent = msg;
      this._errorEl.style.display = 'block';
    } else {
      this._errorEl.style.display = 'none';
      this._errorEl.textContent = '';
    }
  };

  // ---------- 销毁 ----------
  PdfViewer.prototype.destroy = function () {
    this._destroyed = true;
    this._pdfDoc = null;
    // 清空容器但保留容器本身
    while (this.container.firstChild) {
      this.container.removeChild(this.container.firstChild);
    }
    this._canvas = null;
    this._ctx = null;
    this._toolbar = null;
    this._wrapper = null;
    this._loadingEl = null;
    this._errorEl = null;
  };

  // ---------- 暴露到全局 ----------
  window.PdfViewer = PdfViewer;

})();
