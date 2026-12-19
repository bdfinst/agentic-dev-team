package store

import (
	"context"
	"fmt"
)

type Writer struct{ batch [][]byte }

func (w *Writer) Flush(ctx context.Context) error {
	if err := ctx.Err(); err != nil {
		return fmt.Errorf("flush: %w", err)
	}
	w.batch = w.batch[:0]
	return nil
}
