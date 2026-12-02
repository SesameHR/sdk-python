from conftest import Recorder, make_sdk
from sesamehr.modules.expenses import Expense, ExpenseCategory, ExpensePage

# The expenses endpoints nest the list under data.expenses alongside totals,
# with currentPage-style meta (NOT the standard Paginated envelope).
ENVELOPE = {
    "data": {
        "expenses": [
            {
                "id": "exp-1",
                "concept": "Taxi",
                "totalImport": 12.5,
                "currency": "EUR",
                "status": "pending",
                "paymentStatus": {"value": "booked", "reason": None},
                "category": {"id": "cat-1", "name": "transport", "isDefault": True},
                "projectId": "p-1",
            }
        ],
        "totalAmount": 12.5,
        "totalExpenses": 1,
        "totalAmountAccepted": 0,
        "totalPendingToRefund": 12.5,
    },
    "meta": {"currentPage": 1, "lastPage": 3, "total": 5, "perPage": 1},
}


def _params(request):
    return sorted(request.url.params.multi_items())


def test_list_filters_and_envelope():
    recorder = Recorder(ENVELOPE)
    page = make_sdk(recorder).expenses.list(from_="2026-06-01", to="2026-06-30", status="pending")

    assert recorder.last.method == "GET"
    assert recorder.last.url.path == "/api/v3/employee-expenses"
    assert _params(recorder.last) == sorted(
        [("limit", "20"), ("page", "1"), ("from", "2026-06-01"), ("to", "2026-06-30"), ("status", "pending")]
    )
    assert isinstance(page, ExpensePage)
    assert len(page.expenses) == 1
    expense = page.expenses[0]
    assert expense.id == "exp-1"
    assert expense.total_import == 12.5
    assert expense.payment_status.value == "booked"
    assert expense.category.name == "transport"
    assert expense.model_extra == {"projectId": "p-1"}
    assert page.total_amount == 12.5
    assert page.total_pending_to_refund == 12.5
    assert page.meta.current_page == 1
    assert page.meta.last_page == 3
    assert page.meta.total == 5


def test_list_defaults_send_only_pagination():
    recorder = Recorder(ENVELOPE)
    make_sdk(recorder).expenses.list()
    assert _params(recorder.last) == [("limit", "20"), ("page", "1")]


def test_list_takes_meta_from_the_top_level_only():
    recorder = Recorder({"data": {"expenses": [], "meta": {"currentPage": 9}}})
    page = make_sdk(recorder).expenses.list(limit=5, page=2)
    assert _params(recorder.last) == [("limit", "5"), ("page", "2")]
    assert page.expenses == []
    # `{...data, meta: response.meta}`: a meta nested in data is overwritten.
    assert "meta" not in page.model_fields_set


def test_detail_and_categories_unwrap_data():
    recorder = Recorder({"data": {"id": "exp-1", "concept": "Taxi"}})
    sdk = make_sdk(recorder)
    expense = sdk.expenses.detail("exp-1")
    assert recorder.last.url.path == "/api/v3/expenses/exp-1"
    assert isinstance(expense, Expense)
    assert expense.concept == "Taxi"

    recorder.responses = {"data": [{"id": "cat-1", "name": "transport", "isDefault": True}]}
    categories = sdk.expenses.categories()
    assert recorder.last.url.path == "/api/v3/expense-categories"
    assert categories == [ExpenseCategory(id="cat-1", name="transport", is_default=True)]


def test_company_expenses_filters_by_employee():
    recorder = Recorder(ENVELOPE)
    page = make_sdk(recorder).expenses.company_expenses(employee_id="emp-9", status="accepted", limit=50)
    assert recorder.last.url.path == "/api/v3/expenses"
    assert _params(recorder.last) == sorted(
        [("limit", "50"), ("page", "1"), ("status", "accepted"), ("employeeId", "emp-9")]
    )
    assert page.total_expenses == 1
