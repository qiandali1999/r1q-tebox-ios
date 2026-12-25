// Local HTTP adapter for the single iDroid instance. Runs in its container.
package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"io"
	"log"
	"net"
	"net/http"
	"net/http/httputil"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"time"
)

const (
	instance = "r1q-ios"
	sdk19    = "http://127.0.0.1:18089"
	sdk27    = "http://127.0.0.1:8088"
)

type object = map[string]any
type adapter struct {
	old, current *httputil.ReverseProxy
	client       *http.Client
	lifecycle    sync.Mutex
}

func newAdapter() *adapter {
	proxy := func(raw string) *httputil.ReverseProxy {
		target, err := url.Parse(raw)
		if err != nil {
			panic(err)
		}
		return &httputil.ReverseProxy{Rewrite: func(p *httputil.ProxyRequest) { p.SetURL(target) }, Transport: &http.Transport{ResponseHeaderTimeout: 120 * time.Second}}
	}
	return &adapter{old: proxy(sdk19), current: proxy(sdk27), client: &http.Client{Timeout: 90 * time.Second, Transport: &http.Transport{}}}
}
func reply(w http.ResponseWriter, code int, data any, message string) {
	status := code
	if code == 0 {
		status = http.StatusOK
	}
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(status)
	json.NewEncoder(w).Encode(object{"code": code, "data": data, "message": message})
}
func fail(w http.ResponseWriter, status int, msg string) { reply(w, status, nil, msg) }

func (a *adapter) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	p := r.URL.Path
	if r.Header.Get("Origin") != "" {
		fail(w, 403, "仅允许桌面客户端请求")
		return
	}
	if r.URL.RawPath != "" || r.URL.IsAbs() || strings.ContainsAny(p, "\r\n") {
		fail(w, 400, "请求路径无效")
		return
	}
	r.Header.Del("Authorization")
	r.Header.Del("Cookie")
	if p != "/android/"+instance+"/screenshot" && p != "/android" {
		log.Printf("%s %.96q", r.Method, p)
	}
	if r.Method == "GET" {
		if r.ContentLength != 0 || len(r.TransferEncoding) != 0 {
			fail(w, 400, "GET 参数请使用 URL")
			return
		}
		switch p {
		case "/health", "/info", "/android", "/android/" + instance + "/screenshot", "/ws/events", "/ws/clipboard/" + instance:
			a.old.ServeHTTP(w, r)
		case "/android/network/" + instance:
			a.current.ServeHTTP(w, r)
		case "/backend/list":
			status := "connected"
			if _, err := a.state(); err != nil {
				status = "disconnected"
			}
			backend := object{"name": "idroid", "default": true, "status": status}
			reply(w, 0, object{"backends": []object{backend}}, "ok")
		case "/image/list":
			images(w)
		default:
			fail(w, 404, "iOS 未提供此接口")
		}
		return
	}
	if r.Method != "POST" || r.URL.RawQuery != "" || r.Header.Get("Upgrade") != "" {
		fail(w, 405, "不支持的操作")
		return
	}
	switch p {
	case "/android/file/push", "/android/apk/install":
		a.upload(w, r, false)
	case "/android/restart", "/android/start", "/android/stop", "/android/reset", "/android/update", "/android/create", "/android/delete":
		a.manage(w, r)
	case "/android/input/adbtext", "/android/input/key", "/android/input/send", "/android/clipboard", "/android/configure", "/android/network", "/android/display/size":
		body, err := readObject(w, r)
		if err != nil || body["id"] != instance {
			fail(w, 400, "实例 ID 或请求内容无效")
			return
		}
		if p == "/android/input/adbtext" {
			text, ok := body["text"].(string)
			if !ok || text == "" || len(text) > 60000 {
				fail(w, 400, "请输入有效文本")
				return
			}
			if !a.running() {
				fail(w, 409, "云机尚未就绪")
				return
			}
			conn, err := net.Dial("udp4", "127.0.0.1:9905")
			if err == nil {
				defer conn.Close()
				msg, _ := json.Marshal(object{"type": "text", "text": text})
				if len(msg) > 65000 {
					fail(w, 413, "文本过长")
					return
				}
				_, err = conn.Write(msg)
			}
			if err != nil {
				fail(w, 502, "文本发送失败")
				return
			}
			reply(w, 0, object{}, "ok")
			return
		}
		upstream := a.old
		if p == "/android/network" || p == "/android/display/size" {
			upstream = a.current
		}
		setBody(r, body)
		upstream.ServeHTTP(w, r)
	default:
		fail(w, 404, "此项需要在盒子上管理")
	}
}

func readObject(w http.ResponseWriter, r *http.Request) (object, error) {
	raw, err := io.ReadAll(http.MaxBytesReader(w, r.Body, 1024*1024))
	if err != nil {
		return nil, err
	}
	var body object
	if err = json.Unmarshal(raw, &body); err != nil || body == nil {
		return nil, errors.New("invalid JSON")
	}
	return body, nil
}
func setBody(r *http.Request, body object) {
	raw, _ := json.Marshal(body)
	r.Body = io.NopCloser(bytes.NewReader(raw))
	r.ContentLength = int64(len(raw))
	r.TransferEncoding = nil
	r.Header.Set("Content-Type", "application/json")
}
func images(w http.ResponseWriter) {
	var files []object
	for _, name := range []string{"system.img", "vendor.img", "initramfs.img"} {
		info, err := os.Stat(filepath.Join("/base", name))
		if err != nil || !info.Mode().IsRegular() || info.Size() <= 0 {
			fail(w, 503, "iOS 镜像文件不完整")
			return
		}
		files = append(files, object{"name": name, "size": info.Size(), "ready": true})
	}
	variant := object{"variant": "ios", "files": files, "ready": true}
	reply(w, 0, object{"root": "/base", "variants": []object{variant}, "total": 1}, "ok")
}

// The desktop upload button uses the legacy MYTOS port and omits instance_ids.
// Keep this listener separate from the SDK management endpoints.
func (a *adapter) legacyUpload(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost || r.RequestURI != "/upload" ||
		r.Header.Get("Origin") != "" || r.Header.Get("Upgrade") != "" {
		fail(w, 404, "仅支持上传文件")
		return
	}
	a.upload(w, r, true)
}

func listen(addr string, handler http.Handler) {
	server := &http.Server{
		Addr: addr, Handler: handler, ReadHeaderTimeout: 8 * time.Second,
		ReadTimeout: time.Hour, IdleTimeout: 60 * time.Second, MaxHeaderBytes: 65536,
	}
	log.Fatal(server.ListenAndServe())
}

func main() {
	log.SetFlags(log.Ldate | log.Ltime | log.LUTC)
	a := newAdapter()
	go listen("127.0.0.1:18091", http.HandlerFunc(a.legacyUpload))
	listen("127.0.0.1:18090", a)
}
