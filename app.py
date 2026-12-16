import hmac
import os
import time
from datetime import datetime

import streamlit as st

import store


st.set_page_config(page_title="탈퇴 후 정산", layout="wide")

try:
    store.initialize()
except ValueError as exc:
    st.error(str(exc))
    st.stop()

session = st.session_state
st.title("탈퇴 후 정산")
if store.LIVE:
    st.caption("로컬 실습 · 솔라피 문자 발송 · 정산 요청만 기록합니다.")
else:
    st.caption("로컬 실습 · 가상 판매자와 가상 거래 · 인증번호는 화면에 표시합니다.")

page = st.radio("메뉴", ["회원 정산", "탈퇴 후 정산", "관리자"], horizontal=True)
if session.pop("restored", False):
    st.success("기존 계정을 복구했습니다. 회원 정산 메뉴에서 새 아이디로 로그인해 주세요.")


def sign_out(key):
    session.pop(key, None)
    st.rerun()


def show_settlements(rows, can_request):
    if not rows:
        st.info("조회할 미정산 거래가 없습니다.")
        return
    st.metric("미정산 합계", f"{sum(row['amount'] for row in rows):,}원")
    for row in rows:
        with st.container(border=True):
            order, amount, due_on = row["order_no"], row["amount"], row["due_on"]
            st.subheader(f"{order} · {amount:,}원")
            st.caption(f"정산 예정일 {due_on}")
            if row["requested_at"]:
                requested = datetime.fromtimestamp(row["requested_at"], store.KST)
                st.success(f"정산 요청 접수 · {requested:%Y-%m-%d %H:%M}")
            elif can_request:
                if st.button("정산 요청", key="payout_" + order, type="primary"):
                    store.request_payout(session["claim"][0], order)
                    st.rerun()
            else:
                st.write("정산 예정")


if page == "회원 정산":
    st.header("회원 정산 내역")
    member = session.get("member")
    if member and session.get("member_revision") != store.member_revision(member):
        session.pop("member", None)
    if "member" not in session:
        with st.form("member_login"):
            username = st.text_input("아이디", max_chars=50)
            password = st.text_input("비밀번호", type="password", max_chars=100)
            if st.form_submit_button("로그인", type="primary"):
                seller_id = store.login(username.strip(), password)
                if seller_id is None:
                    st.error("로그인 정보를 확인해 주세요. 탈퇴한 경우 탈퇴 후 정산 메뉴를 이용해 주세요.")
                else:
                    session["member"] = seller_id
                    session["member_revision"] = store.member_revision(seller_id)
                    st.rerun()
        st.caption("실습 계정 · active-01 / Demo-2026!")
    else:
        show_settlements(store.settlements(session["member"], False), False)
        if st.button("로그아웃"):
            sign_out("member")

elif page == "탈퇴 후 정산":
    st.header("미정산 내역 조회")
    claim = session.get("claim")
    if claim and claim[1] <= time.time():
        session.pop("claim", None)
        claim = None
    if claim:
        show_settlements(store.settlements(claim[0], True), True)
        if store.can_restore(claim[0]):
            with st.expander("새 아이디로 다시 이용하기"):
                st.info("이전에 가입한 계정이 있습니다. 복구하면 기존 정산 내역을 이어서 볼 수 있습니다.")
                with st.form("restore_account", clear_on_submit=True):
                    new_id = st.text_input("새 아이디", max_chars=40)
                    new_password = st.text_input("새 비밀번호", type="password", max_chars=100)
                    if st.form_submit_button("기존 계정 복구"):
                        error = store.restore_account(claim[0], new_id, new_password)
                        if error:
                            st.error(error)
                        else:
                            session.pop("member", None)
                            session["restored"] = True
                            sign_out("claim")
        if st.button("조회 종료"):
            sign_out("claim")
    else:
        channels = ["직접 가입", "카카오", "Google"]
        channel = st.radio("가입 경로", channels, horizontal=True,
                           index=channels.index(session.get("claim_channel", channels[0])))
        if session.get("claim_channel") != channel:
            for key in ("challenge", "demo_code", "send_attempted", "support_reference"):
                session.pop(key, None)
            session["claim_channel"] = channel
        direct = channel == "직접 가입"
        st.write("정산 조회 또는 기존 계정 복구를 위해 등록했던 연락처를 확인합니다.")
        if not store.LIVE and direct:
            st.caption("탈퇴 계정 · 이탈퇴 / 010-0000-0002　|　프로필 파기 계정 · 박파기 / 010-0000-0003")
        if not store.LIVE and not direct:
            st.caption("예제 이메일 · " + ("kakao-seller@example.com" if channel == "카카오" else "google-seller@example.com"))
        with st.form("claim_identity", clear_on_submit=True):
            if direct:
                name = st.text_input("이름", max_chars=50)
                phone = st.text_input("휴대폰 번호", placeholder="010-0000-0000", max_chars=20)
            else:
                email = st.text_input("가입 시 등록한 이메일", max_chars=254)
            if st.form_submit_button("인증번호 보내기"):
                challenge, demo_code = (store.issue_code(name, phone) if direct
                                        else store.issue_email_code(channel, email))
                session["send_attempted"] = True
                if challenge:
                    session["challenge"] = challenge
                    session["demo_code"] = demo_code
        if session.get("send_attempted"):
            st.info("등록 정보가 일치하고 발송 가능한 경우 인증번호가 발송됩니다. 다시 요청하려면 1분 뒤 시도해 주세요.")
        if session.get("demo_code"):
            st.info(f"실습용 인증번호 · {session['demo_code']} · 5분 이내 입력")
        with st.form("claim_otp", clear_on_submit=True):
            code = st.text_input("인증번호 6자리", max_chars=6)
            if st.form_submit_button("인증하고 조회", type="primary"):
                seller_id = store.verify_code(session.get("challenge"), code.strip())
                if seller_id is None:
                    st.error("인증번호가 틀렸거나 만료되었습니다. 번호를 확인하거나 다시 받아 주세요.")
                else:
                    session["claim"] = (seller_id, time.time() + 900)
                    for key in ("demo_code", "challenge", "send_attempted"):
                        session.pop(key, None)
                    st.rerun()
        if not direct:
            with st.expander("이메일을 제공하지 않았거나 사용할 수 없습니다"):
                st.write("담당자가 정산 거래 기록과 신청인의 권한을 확인해야 합니다. 접수번호를 보관해 주세요.")
                if st.button("운영팀 확인 요청") and not session.get("support_reference"):
                    session["support_reference"] = store.open_support_ticket(channel)
                if session.get("support_reference"):
                    st.success(f"확인 요청 접수 · {session['support_reference']}")

else:
    st.header("판매자별 미정산 내역")
    if session.get("admin_until", 0) <= time.time():
        with st.form("admin_login"):
            password = st.text_input("관리자 비밀번호", type="password", max_chars=256)
            if st.form_submit_button("관리자 로그인", type="primary"):
                expected = os.environ["SETTLEMENT_ADMIN_PASSWORD"] if store.LIVE else "Admin-2026!"
                if hmac.compare_digest(password.encode(), expected.encode()):
                    session["admin_until"] = time.time() + 900
                    st.rerun()
                st.error("관리자 비밀번호를 확인해 주세요.")
        if not store.LIVE:
            st.caption("실습 관리자 비밀번호 · Admin-2026!")
    else:
        rows = store.admin_settlements()
        sellers = {}
        for row in rows:
            account_state = ("활성" if row["withdrawn_at"] is None else
                             "탈퇴" if row["provider"] else
                             "탈퇴" if row["has_profile"] else "프로필 파기")
            seller = sellers.setdefault(row["id"], {
                "판매자": row["name"], "계정 상태": account_state, "미정산액": 0, "요청액": 0,
            })
            seller["미정산액"] += row["amount"]
            if row["requested_at"]:
                seller["요청액"] += row["amount"]
        st.metric("전체 미정산액", f"{sum(row['amount'] for row in rows):,}원")
        st.dataframe([{**seller, "미정산액": f"{seller['미정산액']:,}원",
                       "요청액": f"{seller['요청액']:,}원"} for seller in sellers.values()],
                     hide_index=True)
        only_requested = st.checkbox("정산 요청 접수 건만 보기")
        st.dataframe([{
            "판매자": row["name"], "가입 경로": row["provider"] or "직접 가입",
            "정산번호": row["order_no"], "예정액": f"{row['amount']:,}원",
            "예정일": row["due_on"], "요청 상태": "접수" if row["requested_at"] else "요청 전",
        } for row in rows if not only_requested or row["requested_at"]], hide_index=True)
        with st.expander("이메일 확인이 어려운 판매자 접수"):
            tickets = store.support_tickets()
            if tickets:
                st.dataframe([{"접수번호": t["reference"], "가입 경로": t["provider"],
                               "접수 시각": datetime.fromtimestamp(t["created_at"], store.KST).strftime("%Y-%m-%d %H:%M")}
                              for t in tickets], hide_index=True)
            else:
                st.caption("접수된 확인 요청이 없습니다.")
        if not store.LIVE:
            with st.expander("실습 계정 상태 변경"):
                selected = st.selectbox("판매자", [row["id"] for row in rows if not row["provider"]],
                                        format_func=lambda key: sellers[key]["판매자"])
                state = sellers[selected]["계정 상태"]
                if st.button("탈퇴 처리", disabled=state != "활성"):
                    store.withdraw(selected)
                    st.rerun()
                if st.button("회원 프로필 파기", disabled=state != "탈퇴"):
                    store.purge_profile(selected)
                    st.rerun()
        if st.button("관리자 로그아웃"):
            sign_out("admin_until")
