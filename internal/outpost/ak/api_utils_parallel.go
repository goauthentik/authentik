package ak

import (
	"errors"
	"fmt"
	"net/http"
	"sync"
	"time"

	log "github.com/sirupsen/logrus"
)

// parallelPageAttempts is how often one page is tried before the whole fetch fails.
const parallelPageAttempts = 4

// parallelPageBackoff is the pause before the first retry of a page; it doubles each time.
// A variable so that tests do not have to wait.
var parallelPageBackoff = 500 * time.Millisecond

// ParallelPaginator fetches every object of an API endpoint like Paginator, but fetches the pages
// after the first with up to opts.Concurrency requests at a time. The first page tells it how many
// pages there are. With a Concurrency of 1 or less it is Paginator, unchanged.
//
// Unlike Paginator it never returns a partial result: a page that still fails after a few tries
// (client errors are not retried) makes it return the error and no objects, so that a caller that
// builds a directory from the result keeps what it had instead of serving a truncated one.
// The objects are in page order, as Paginator returns them.
func ParallelPaginator[Tobj any, Treq any, Tres PaginatorResponse[Tobj]](
	req PaginatorRequest[Treq, Tres],
	opts PaginatorOptions,
) ([]Tobj, error) {
	if opts.Concurrency <= 1 {
		return Paginator(req, opts)
	}
	logger := opts.Logger
	if logger == nil {
		logger = log.NewEntry(log.StandardLogger())
	}

	fetchPage := func(page int32) (Tres, error) {
		var res Tres
		var err error
		backoff := parallelPageBackoff
		for attempt := 1; attempt <= parallelPageAttempts; attempt++ {
			var hres *http.Response
			pr := any(req.Page(page)).(PaginatorRequest[Treq, Tres])
			pr = any(pr.PageSize(int32(opts.PageSize))).(PaginatorRequest[Treq, Tres])
			res, hres, err = pr.Execute()
			if err == nil {
				return res, nil
			}
			logger.WithError(err).WithField("page", page).WithField("attempt", attempt).Warning("failed to fetch page")
			if hres != nil && hres.StatusCode >= 400 && hres.StatusCode < 500 {
				break
			}
			if attempt < parallelPageAttempts {
				time.Sleep(backoff)
				backoff *= 2
			}
		}
		return res, err
	}

	first, err := fetchPage(1)
	if err != nil {
		return nil, err
	}
	totalPages := int(first.GetPagination().TotalPages)
	if totalPages <= 1 {
		return first.GetResults(), nil
	}

	pages := make([][]Tobj, totalPages)
	pages[0] = first.GetResults()

	var (
		wg   sync.WaitGroup
		mu   sync.Mutex
		errs []error
	)
	jobs := make(chan int32)
	workers := min(opts.Concurrency, totalPages-1)
	for range workers {
		wg.Go(func() {
			for page := range jobs {
				res, err := fetchPage(page)
				mu.Lock()
				if err != nil {
					errs = append(errs, fmt.Errorf("page %d: %w", page, err))
				} else {
					pages[page-1] = res.GetResults()
				}
				mu.Unlock()
			}
		})
	}
	for page := 2; page <= totalPages; page++ {
		mu.Lock()
		failed := len(errs) > 0
		mu.Unlock()
		if failed {
			break // no point fetching more pages of a result that is already unusable
		}
		jobs <- int32(page)
	}
	close(jobs)
	wg.Wait()
	if len(errs) > 0 {
		return nil, errors.Join(errs...)
	}

	n := 0
	for _, p := range pages {
		n += len(p)
	}
	objects := make([]Tobj, 0, n)
	for _, p := range pages {
		objects = append(objects, p...)
	}
	if expected := int(first.GetPagination().Count); expected != len(objects) {
		// The directory changed while it was being read; the next refresh corrects it.
		logger.WithField("expected", expected).WithField("got", len(objects)).Warning("object count differs from the first page")
	}
	return objects, nil
}
