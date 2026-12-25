package main

import (
	"archive/zip"
	_ "embed"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"os/exec"
	"path"
	"path/filepath"
	"strings"
	"syscall"
)

//go:embed install.py
var installer string

func validArchive(filename string) error {
	archive, err := zip.OpenReader(filename)
	if err != nil {
		return errors.New("IPA 格式无效")
	}
	defer archive.Close()
	var size uint64
	var app string
	for _, entry := range archive.File {
		name := strings.TrimSuffix(entry.Name, "/")
		if strings.Contains(name, "\\") || path.IsAbs(name) || path.Clean(name) != name || name == ".." || strings.HasPrefix(name, "../") || (!entry.Mode().IsRegular() && !entry.Mode().IsDir()) {
			return errors.New("IPA 包含不支持的文件类型或路径")
		}
		if entry.UncompressedSize64 > 8<<30 || size+entry.UncompressedSize64 > 8<<30 {
			return errors.New("IPA 解包超过 8 GiB")
		}
		size += entry.UncompressedSize64
		parts := strings.Split(name, "/")
		if len(parts) == 3 && parts[0] == "Payload" && strings.HasSuffix(parts[1], ".app") && parts[2] == "Info.plist" {
			if app != "" {
				return errors.New("IPA 包含多个主应用")
			}
			app = parts[1]
		}
	}
	if app == "" {
		return errors.New("IPA 缺少应用信息")
	}
	return nil
}

func saveDownload(src, name string) error {
	dir := "/firmware/root/private/var/mobile/Media/Downloads"
	if resolved, err := filepath.EvalSymlinks(filepath.Dir(dir)); err != nil || resolved != filepath.Dir(dir) {
		return errors.New("iOS 文件目录不可用")
	}
	if err := os.MkdirAll(dir, 0755); err != nil {
		return err
	}
	if resolved, err := filepath.EvalSymlinks(dir); err != nil || resolved != dir {
		return errors.New("下载目录无效")
	}
	dest := filepath.Join(dir, name)
	tmp, err := os.CreateTemp(dir, ".tebox-*")
	if err != nil {
		return err
	}
	defer os.Remove(tmp.Name())
	defer tmp.Close()
	input, err := os.Open(src)
	if err != nil {
		return err
	}
	defer input.Close()
	if _, err = io.Copy(tmp, input); err != nil {
		return err
	}
	if err = tmp.Chmod(0644); err != nil {
		return err
	}
	if err = syscall.Setxattr(tmp.Name(), "user.idroid.owner", []byte{245, 1, 0, 0, 245, 1, 0, 0}, 0); err != nil {
		return err
	}
	if err = tmp.Close(); err != nil {
		return err
	}
	err = os.Link(tmp.Name(), dest)
	if os.IsExist(err) {
		return errors.New("已存在同名文件，请改名后上传")
	}
	return err
}
func processFile(src, name string, install bool) (string, error) {
	if name == "" || name == "." || name == ".." || strings.HasPrefix(name, ".") || strings.ContainsAny(name, "/\\\x00\r\n") {
		return "", errors.New("文件名无效")
	}
	switch strings.ToLower(filepath.Ext(name)) {
	case ".ipa":
		if err := validArchive(src); err != nil {
			return "", err
		}
		out, err := exec.Command("python3", "-I", "-c", installer, src).CombinedOutput()
		if err != nil {
			return "", fmt.Errorf("安装提交失败 %s", strings.TrimSpace(string(out)))
		}
		return "已提交 iOS 安装，等待桌面完成注册", nil
	case ".apk", ".xapk", ".apks":
		return "", errors.New("此云机为 iOS，请上传 IPA")
	}
	if install {
		return "", errors.New("安装接口需要 IPA 文件")
	}
	if err := saveDownload(src, name); err != nil {
		return "", err
	}
	return "/private/var/mobile/Media/Downloads/" + name, nil
}
func (a *adapter) upload(w http.ResponseWriter, r *http.Request, legacy bool) {
	if !a.lifecycle.TryLock() {
		fail(w, 409, "请等待当前传输或实例操作完成")
		return
	}
	defer a.lifecycle.Unlock()
	_, readyErr := os.Stat("/firmware/root/private/var/idroid/home-ready")
	if !a.running() || readyErr != nil {
		fail(w, 409, "请等待 iOS 桌面就绪")
		return
	}
	r.Body = http.MaxBytesReader(w, r.Body, 4<<30)
	reader, err := r.MultipartReader()
	if err != nil {
		fail(w, 400, "需要 multipart 表单")
		return
	}
	temp, err := os.MkdirTemp("", "tebox-file-")
	if err != nil {
		fail(w, 500, "临时目录不可用")
		return
	}
	defer os.RemoveAll(temp)
	var name string
	var ids []string
	hasTarget := false
	src := filepath.Join(temp, "upload.ipa")
	for {
		part, e := reader.NextPart()
		if e == io.EOF {
			break
		}
		if e != nil {
			fail(w, 400, "上传中断或超过 4 GiB")
			return
		}
		if part.FormName() == "file" {
			if name != "" || part.FileName() == "" {
				fail(w, 400, "每次上传一个文件")
				return
			}
			name = part.FileName()
			f, e := os.OpenFile(src, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
			if e != nil {
				fail(w, 500, "临时文件创建失败")
				return
			}
			_, e = io.Copy(f, part)
			closeErr := f.Close()
			if e != nil || closeErr != nil {
				fail(w, 400, "文件传输失败，请检查大小和磁盘空间")
				return
			}
			continue
		}
		field, e := io.ReadAll(io.LimitReader(part, 65537))
		if e != nil || len(field) > 65536 {
			fail(w, 400, "字段无效")
			return
		}
		switch part.FormName() {
		case "instance_ids", "instance_ids[]", "instance_id", "id":
			hasTarget = true
			var values []string
			if json.Unmarshal(field, &values) != nil {
				values = []string{string(field)}
			}
			ids = append(ids, values...)
		}
	}
	if legacy && !hasTarget {
		ids = []string{instance}
	}
	if len(ids) != 1 || ids[0] != instance || name == "" {
		fail(w, 400, "仅支持 r1q-ios 单实例和一个文件")
		return
	}
	detail, err := processFile(src, name, r.URL.Path == "/android/apk/install")
	if legacy {
		if err != nil {
			fail(w, 400, err.Error())
			return
		}
		reply(w, 0, object{"path": detail, "name": name}, "ok")
		return
	}
	result := object{"instance_id": instance, "ok": err == nil, "detail": detail}
	if err != nil {
		result["error"] = err.Error()
	}
	reply(w, 0, object{"results": []object{result}}, "ok")
}
