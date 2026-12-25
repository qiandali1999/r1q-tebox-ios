package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"time"
)

type machine struct {
	ID    string `json:"id"`
	State string `json:"state"`
}

func (a *adapter) state() (string, error) {
	res, err := a.client.Get(sdk19 + "/android")
	if err != nil {
		return "", err
	}
	defer res.Body.Close()
	var listing struct {
		Code *int `json:"code"`
		Data struct {
			Instances []machine `json:"instances"`
		} `json:"data"`
	}
	if err = json.NewDecoder(res.Body).Decode(&listing); err != nil {
		return "", err
	}
	rows := listing.Data.Instances
	if res.StatusCode != 200 || listing.Code == nil || *listing.Code != 0 || rows == nil || len(rows) > 1 {
		return "", errors.New("invalid instance list")
	}
	if len(rows) == 0 {
		return "absent", nil
	}
	if rows[0].ID != instance || rows[0].State == "" {
		return "", errors.New("unexpected instance")
	}
	return rows[0].State, nil
}
func (a *adapter) running() bool {
	state, err := a.state()
	return err == nil && state == "running"
}

func (a *adapter) call(action string, body object) (object, error) {
	raw, _ := json.Marshal(body)
	res, err := a.client.Post(sdk19+"/android/"+action, "application/json", bytes.NewReader(raw))
	if err != nil {
		return nil, err
	}
	defer res.Body.Close()
	var result struct {
		Code    *int
		Data    object
		Message string
	}
	if err = json.NewDecoder(io.LimitReader(res.Body, 2<<20)).Decode(&result); err != nil {
		return nil, err
	}
	if result.Code == nil || *result.Code != 0 || res.StatusCode != 200 {
		return nil, fmt.Errorf("%s 失败 %s", action, result.Message)
	}
	return result.Data, nil
}

// Back up the stopped guest before removing its iOS data layer.
func archiveGuest() (string, error) {
	root := "/data/client-backups"
	if err := os.MkdirAll(root, 0700); err != nil {
		return "", err
	}
	dir, err := os.MkdirTemp(root, time.Now().UTC().Format("20060102T150405Z-"))
	if err != nil {
		return "", err
	}
	complete := false
	defer func() {
		if !complete {
			os.RemoveAll(dir)
		}
	}()
	args := []string{"-a", "--preserve=xattr", "--sparse=always", "/data/idroid-instance.json", "/base/.source-sha256"}
	for _, part := range []string{"upper", "disks", "location.conf"} {
		path := filepath.Join("/data", part)
		if _, e := os.Lstat(path); e == nil {
			args = append(args, path)
		} else if !os.IsNotExist(e) {
			return "", e
		}
	}
	if err = exec.Command("cp", append(args, dir)...).Run(); err != nil {
		return "", errors.New("备份失败，请检查镜像标识和 /mmc 空间")
	}
	if err = os.WriteFile(filepath.Join(dir, ".complete"), []byte(instance), 0600); err != nil {
		return "", err
	}
	complete = true
	return filepath.Base(dir), nil
}

func resources(input object) (object, error) {
	out := object{"id": instance}
	if name, ok := input["name"]; ok {
		s, ok := name.(string)
		if !ok || len(s) > 128 || strings.ContainsAny(s, "\x00\n\r") {
			return nil, errors.New("名称无效")
		}
		if strings.TrimSpace(s) != "" {
			out["name"] = s
		}
	}
	for key, limits := range map[string][2]int{"cpu_cores": {1, 8}, "memory_mb": {1024, 12288}, "disk_mb": {1024, 131072}} {
		value, exists := input[key]
		if !exists || value == nil || value == float64(0) {
			continue
		}
		n, ok := value.(float64)
		if !ok || n != float64(int(n)) || int(n) < limits[0] || int(n) > limits[1] {
			return nil, fmt.Errorf("%s 超出范围 %d–%d", key, limits[0], limits[1])
		}
		out[key] = int(n)
	}
	return out, nil
}
func (a *adapter) create(body object) (object, error) {
	if variant, ok := body["variant"]; ok && variant != "" && variant != "ios" && variant != "base" {
		return nil, errors.New("本实例仅支持已部署的 ios 镜像")
	}
	options, err := resources(body)
	if err != nil {
		return nil, err
	}
	name, _ := options["name"].(string)
	delete(options, "id")
	options["name"] = instance
	result, err := a.call("create", options)
	if err != nil {
		return nil, err
	}
	if name != "" && name != instance {
		if _, err := a.call("update", object{"id": instance, "name": name}); err != nil {
			return nil, fmt.Errorf("已创建 %s，改名失败，请刷新后编辑名称: %w", instance, err)
		}
		if row, ok := result["instance"].(map[string]any); ok {
			row["name"] = name
		}
	}
	return result, nil
}
func (a *adapter) manage(w http.ResponseWriter, r *http.Request) {
	action := strings.TrimPrefix(r.URL.Path, "/android/")
	body, err := readObject(w, r)
	if err != nil || (action != "create" && body["id"] != instance) {
		fail(w, 400, "实例或参数无效")
		return
	}
	if !a.lifecycle.TryLock() {
		fail(w, 409, "有操作正在进行，请稍后刷新")
		return
	}
	defer a.lifecycle.Unlock()
	state, err := a.state()
	if err != nil {
		fail(w, 502, "无法核实实例状态")
		return
	}
	if action != "create" && state == "absent" {
		fail(w, 404, "实例不存在")
		return
	}
	id := object{"id": instance}
	var result object
	switch action {
	case "create":
		if state != "absent" {
			fail(w, 409, "此 iOS 运行时已有一个实例，无法重复创建")
			return
		}
		result, err = a.create(body)
	case "update":
		if state != "stopped" {
			fail(w, 409, "请先关机再修改实例")
			return
		}
		opts, e := resources(body)
		if e != nil {
			fail(w, 400, e.Error())
			return
		}
		delete(opts, "disk_mb")
		if len(opts) == 1 {
			fail(w, 400, "支持修改名称、CPU 核数和内存")
			return
		}
		result, err = a.call("update", opts)
	case "restart":
		result, err = a.call("reset", object{"id": instance, "wipe_data": false})
	case "reset", "delete":
		wipe, ok := body["wipe_data"].(bool)
		if !ok && body["wipe_data"] != nil {
			fail(w, 400, "wipe_data 必须为布尔值")
			return
		}
		if action == "delete" || wipe {
			if state != "stopped" {
				fail(w, 409, "请先关机，系统会先备份再清理云机")
				return
			}
			backup, e := archiveGuest()
			if e != nil {
				fail(w, 500, e.Error())
				return
			}
			result, err = a.call("reset", object{"id": instance, "wipe_data": true})
			if err == nil {
				// Some runtimes reset upper/work but leave the old disk folder populated.
				dir := "/data/disks"
				entries, readErr := os.ReadDir(dir)
				if readErr != nil && !os.IsNotExist(readErr) {
					err = readErr
				} else if len(entries) > 0 {
					err = os.Rename(dir, filepath.Join("/data/client-backups", backup, "retired-disks"))
					if err == nil {
						err = os.Mkdir(dir, 0755)
					}
				}
			}
			if err == nil && action == "delete" {
				result, err = a.call("delete", id)
			}
			if err != nil {
				fail(w, 502, "请检查实例状态，备份目录 "+backup+"，"+err.Error())
				return
			}
			result = object{"backup": backup}
		} else {
			result, err = a.call("reset", object{"id": instance, "wipe_data": false})
		}
	case "start", "stop":
		result, err = a.call(action, id)
	}
	if err != nil {
		fail(w, 409, err.Error())
		return
	}
	reply(w, 0, result, "ok")
}
