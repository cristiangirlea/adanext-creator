package main

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"github.com/cristiangirlea/adanext-ada/approval"
	"github.com/cristiangirlea/adanext-ada/tool"
	"os"
	"path/filepath"
	"time"
)

type fake struct{}

func (fake) Ask(_ context.Context, req approval.Request) (approval.Decision, error) {
	if req.Tool != "studio__shorts" && req.Tool != "studio__thumbnails" {
		panic("unexpected tool")
	}
	fmt.Println("synthetic approval", req.Tool)
	return approval.Decision{Approved: true, By: "test", At: time.Now()}, nil
}

func main() {
	if len(os.Args) != 4 {
		panic("usage: ada.go python creator.py scratch-directory")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 2*time.Minute)
	defer cancel()
	r := new(tool.Registry)
	defer r.Close()
	for _, s := range []tool.MCPConfig{
		{Name: "creator", Command: os.Args[1], Args: []string{"-B", os.Args[2], "serve"}, Effect: tool.Read},
		{Name: "studio", Command: os.Args[1], Args: []string{"-B", os.Args[2], "serve", "--media", os.Args[3]}, Env: map[string]string{"CREATOR_FFMPEG": os.Getenv("CREATOR_FFMPEG")}, Effect: tool.Write},
	} {
		if err := r.AddMCP(ctx, s); err != nil {
			panic(err)
		}
	}
	if len(r.Specs()) != 9 {
		panic("unexpected tool list")
	}
	for _, s := range r.Specs() {
		fmt.Println(s.Name)
	}
	for _, name := range []string{"brief", "package", "edit", "week", "retention", "ideas", "replies"} {
		data, err := os.ReadFile(filepath.Join(filepath.Dir(os.Args[2]), "examples", name+".json"))
		if err != nil {
			panic(err)
		}
		got, err := r.Run(ctx, "creator__"+name, data)
		if err != nil {
			panic(err)
		}
		if !json.Valid([]byte(got)) {
			panic("result")
		}
		fmt.Println(name, len(got))
	}
	_, err := r.Run(ctx, "studio__shorts", []byte("{}"))
	if !errors.Is(err, tool.ErrNoApprover) {
		panic(fmt.Sprint(err))
	}
	fmt.Println("write refused without approval")
	r.Recorder = approval.Log(os.Args[3])
	ctx = approval.WithApprover(ctx, fake{})
	for _, name := range []string{"thumbnails", "shorts"} {
		data, err := os.ReadFile(filepath.Join(filepath.Dir(os.Args[2]), "examples", name+".json"))
		if err != nil {
			panic(err)
		}
		got, err := r.Run(ctx, "studio__"+name, data)
		if err != nil {
			panic(err)
		}
		var out struct{ Files []string }
		if json.Unmarshal([]byte(got), &out) != nil || len(out.Files) == 0 {
			panic("missing outputs")
		}
		for _, path := range out.Files {
			if !filepath.IsLocal(path) {
				panic("output path")
			}
			st, err := os.Stat(filepath.Join(os.Args[3], path))
			if err != nil || st.Size() == 0 {
				panic("empty output")
			}
		}
		fmt.Println(got)
	}
}
