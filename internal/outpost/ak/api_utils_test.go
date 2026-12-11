package ak

import (
	"errors"
	"net/http"
	"testing"

	"github.com/stretchr/testify/assert"
	api "goauthentik.io/packages/client-go"
)

type fakeAPIType struct{}

type fakeAPIResponse struct {
	results    []fakeAPIType
	pagination api.Pagination
}

func (fapi *fakeAPIResponse) GetResults() []fakeAPIType     { return fapi.results }
func (fapi *fakeAPIResponse) GetPagination() api.Pagination { return fapi.pagination }

type fakeAPIRequest struct {
	res  *fakeAPIResponse
	http *http.Response
	err  error
}

func (fapi *fakeAPIRequest) Page(page int32) *fakeAPIRequest     { return fapi }
func (fapi *fakeAPIRequest) PageSize(size int32) *fakeAPIRequest { return fapi }
func (fapi *fakeAPIRequest) Execute() (*fakeAPIResponse, *http.Response, error) {
	return fapi.res, fapi.http, fapi.err
}

func Test_Simple(t *testing.T) {
	req := &fakeAPIRequest{
		res: &fakeAPIResponse{
			results: []fakeAPIType{
				{},
			},
			pagination: api.Pagination{
				TotalPages: 1,
			},
		},
	}
	res, err := Paginator(req, PaginatorOptions{})
	assert.NoError(t, err)
	assert.Len(t, res, 1)
}

func Test_BadRequest(t *testing.T) {
	req := &fakeAPIRequest{
		http: &http.Response{
			StatusCode: 400,
		},
		err: errors.New("foo"),
	}
	res, err := Paginator(req, PaginatorOptions{})
	assert.Error(t, err)
	assert.Equal(t, []fakeAPIType{}, res)
}

type fakeMultiPageAPIRequest struct {
	t     *testing.T
	page  int32
	calls int
}

func (fapi *fakeMultiPageAPIRequest) Page(page int32) *fakeMultiPageAPIRequest {
	fapi.page = page
	return fapi
}

func (fapi *fakeMultiPageAPIRequest) PageSize(size int32) *fakeMultiPageAPIRequest {
	return fapi
}

func (fapi *fakeMultiPageAPIRequest) Execute() (*fakeAPIResponse, *http.Response, error) {
	fapi.calls++
	if fapi.calls > 5 {
		fapi.t.Fatalf("Paginator looped indefinitely on page %d (%d calls)", fapi.page, fapi.calls)
	}
	if fapi.page == 1 {
		return &fakeAPIResponse{
			results: []fakeAPIType{{}},
			pagination: api.Pagination{
				Next:       2,
				TotalPages: 2,
			},
		}, &http.Response{StatusCode: 200}, nil
	}
	return nil, &http.Response{StatusCode: 500}, errors.New("page 2 failed")
}

func Test_SecondPageError(t *testing.T) {
	req := &fakeMultiPageAPIRequest{t: t}
	res, err := Paginator(req, PaginatorOptions{})
	assert.Error(t, err)
	assert.Len(t, res, 1)
	assert.Equal(t, 2, req.calls)
}

// func Test_PaginatorCompile(t *testing.T) {
// 	req := api.ApiCoreUsersListRequest{}
// 	Paginator(req, PaginatorOptions{
// 		PageSize: 100,
// 	})
// }

// func Test_PaginatorCompileExplicit(t *testing.T) {
// 	req := api.ApiCoreUsersListRequest{}
// 	Paginator[
// 		api.User,
// 		api.ApiCoreUsersListRequest,
// 		*api.PaginatedUserList,
// 	](req, PaginatorOptions{
// 		PageSize: 100,
// 	})
// }

// func Test_PaginatorCompileOther(t *testing.T) {
// 	req := api.ApiOutpostsProxyListRequest{}
// 	Paginator(req, PaginatorOptions{
// 		PageSize: 100,
// 	})
// }
