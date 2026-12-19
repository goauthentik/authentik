package ak

import (
	"errors"
	"net/http"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	api "goauthentik.io/packages/client-go"
)

// fakeServer serves the numbers 0..total-1 in pages, like a paginated API endpoint.
type fakeServer struct {
	total    int
	failPage map[int32]int // page -> how many requests for it fail before one works
	status   int           // status of a failure
	mu       sync.Mutex
	requests map[int32]int
	inFlight atomic.Int32
	maxSeen  atomic.Int32
	delay    time.Duration
}

type fakeRes struct {
	results    []int
	pagination api.Pagination
}

func (r fakeRes) GetResults() []int             { return r.results }
func (r fakeRes) GetPagination() api.Pagination { return r.pagination }

type fakeReq struct {
	s        *fakeServer
	page     int32
	pageSize int32
}

func (r fakeReq) Page(p int32) fakeReq     { r.page = p; return r }
func (r fakeReq) PageSize(n int32) fakeReq { r.pageSize = n; return r }
func (r fakeReq) Execute() (fakeRes, *http.Response, error) {
	s := r.s
	cur := s.inFlight.Add(1)
	for {
		m := s.maxSeen.Load()
		if cur <= m || s.maxSeen.CompareAndSwap(m, cur) {
			break
		}
	}
	defer s.inFlight.Add(-1)
	if s.delay > 0 {
		time.Sleep(s.delay)
	}
	s.mu.Lock()
	s.requests[r.page]++
	n := s.requests[r.page]
	s.mu.Unlock()
	if left, ok := s.failPage[r.page]; ok && n <= left {
		return fakeRes{}, &http.Response{StatusCode: s.status}, errors.New("boom")
	}
	size := int(r.pageSize)
	pages := (s.total + size - 1) / size
	lo := int(r.page-1) * size
	hi := min(lo+size, s.total)
	out := make([]int, 0, hi-lo)
	for i := lo; i < hi; i++ {
		out = append(out, i)
	}
	p := api.Pagination{Count: float32(s.total), Current: float32(r.page), TotalPages: float32(pages)}
	if int(r.page) < pages {
		p.Next = float32(r.page + 1)
	}
	return fakeRes{results: out, pagination: p}, &http.Response{StatusCode: 200}, nil
}

func newFake(total int) *fakeServer {
	return &fakeServer{total: total, failPage: map[int32]int{}, status: 500, requests: map[int32]int{}}
}

func checkSequence(t *testing.T, got []int, total int) {
	t.Helper()
	if len(got) != total {
		t.Fatalf("want %d objects, got %d", total, len(got))
	}
	for i, v := range got {
		if v != i {
			t.Fatalf("objects are out of order at %d: %d", i, v)
		}
	}
}

func TestParallelPaginatorReturnsEveryObjectInPageOrder(t *testing.T) {
	for _, total := range []int{0, 1, 49, 50, 51, 500, 1234} {
		s := newFake(total)
		got, err := ParallelPaginator[int, fakeReq, fakeRes](fakeReq{s: s}, PaginatorOptions{PageSize: 50, Concurrency: 4})
		if err != nil {
			t.Fatalf("total %d: %v", total, err)
		}
		checkSequence(t, got, total)
	}
}

func TestParallelPaginatorMatchesPaginator(t *testing.T) {
	a, _ := Paginator[int, fakeReq, fakeRes](fakeReq{s: newFake(777)}, PaginatorOptions{PageSize: 50})
	b, err := ParallelPaginator[int, fakeReq, fakeRes](fakeReq{s: newFake(777)}, PaginatorOptions{PageSize: 50, Concurrency: 8})
	if err != nil || len(a) != len(b) {
		t.Fatalf("lengths differ: %d, %d, %v", len(a), len(b), err)
	}
	for i := range a {
		if a[i] != b[i] {
			t.Fatalf("differ at %d", i)
		}
	}
}

func TestParallelPaginatorWithConcurrencyOneIsPaginator(t *testing.T) {
	s := newFake(300)
	s.delay = 5 * time.Millisecond
	got, err := ParallelPaginator[int, fakeReq, fakeRes](fakeReq{s: s}, PaginatorOptions{PageSize: 50, Concurrency: 1})
	if err != nil {
		t.Fatal(err)
	}
	checkSequence(t, got, 300)
	if s.maxSeen.Load() != 1 {
		t.Fatalf("with a concurrency of 1 the requests are one at a time, saw %d", s.maxSeen.Load())
	}
}

func TestParallelPaginatorNeverExceedsTheConcurrencyLimit(t *testing.T) {
	s := newFake(2000)
	s.delay = 10 * time.Millisecond
	got, err := ParallelPaginator[int, fakeReq, fakeRes](fakeReq{s: s}, PaginatorOptions{PageSize: 50, Concurrency: 4})
	if err != nil {
		t.Fatal(err)
	}
	checkSequence(t, got, 2000)
	if m := s.maxSeen.Load(); m > 4 || m < 2 {
		t.Fatalf("want between 2 and 4 requests at a time, saw %d", m)
	}
}

func TestParallelPaginatorRetriesAServerError(t *testing.T) {
	parallelPageBackoff = time.Millisecond
	s := newFake(400)
	s.failPage[3] = 2 // two failures, then it works
	got, err := ParallelPaginator[int, fakeReq, fakeRes](fakeReq{s: s}, PaginatorOptions{PageSize: 50, Concurrency: 4})
	if err != nil {
		t.Fatalf("a page that works on the third try must not fail the fetch: %v", err)
	}
	checkSequence(t, got, 400)
	if s.requests[3] != 3 {
		t.Fatalf("page 3 should have been asked 3 times, got %d", s.requests[3])
	}
}

func TestParallelPaginatorReturnsNothingWhenAPageKeepsFailing(t *testing.T) {
	parallelPageBackoff = time.Millisecond
	s := newFake(400)
	s.failPage[5] = 100
	got, err := ParallelPaginator[int, fakeReq, fakeRes](fakeReq{s: s}, PaginatorOptions{PageSize: 50, Concurrency: 4})
	if err == nil {
		t.Fatal("a page that keeps failing must fail the fetch")
	}
	if got != nil {
		t.Fatalf("a failed fetch must not return a partial result, got %d objects", len(got))
	}
	if s.requests[5] != parallelPageAttempts {
		t.Fatalf("page 5 should have been tried %d times, got %d", parallelPageAttempts, s.requests[5])
	}
}

func TestParallelPaginatorDoesNotRetryAClientError(t *testing.T) {
	parallelPageBackoff = time.Millisecond
	s := newFake(400)
	s.failPage[4] = 100
	s.status = 403
	_, err := ParallelPaginator[int, fakeReq, fakeRes](fakeReq{s: s}, PaginatorOptions{PageSize: 50, Concurrency: 4})
	if err == nil {
		t.Fatal("expected an error")
	}
	if s.requests[4] != 1 {
		t.Fatalf("a 403 must not be retried, page 4 was asked %d times", s.requests[4])
	}
}

func TestParallelPaginatorFailureOfTheFirstPage(t *testing.T) {
	parallelPageBackoff = time.Millisecond
	s := newFake(400)
	s.failPage[1] = 100
	got, err := ParallelPaginator[int, fakeReq, fakeRes](fakeReq{s: s}, PaginatorOptions{PageSize: 50, Concurrency: 4})
	if err == nil || got != nil {
		t.Fatalf("want an error and no objects, got %v, %v", got, err)
	}
}
