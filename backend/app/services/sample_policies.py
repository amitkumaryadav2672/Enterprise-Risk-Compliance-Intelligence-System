from pathlib import Path
import fitz

SAMPLE_DOCS_DIR = Path(__file__).resolve().parent.parent.parent.parent / "sample_documents"

SAMPLE_POLICIES: list[tuple[str, str]] = [
    (
        "Employee_Data_Management_Policy.pdf",
        """Employee Data Management Policy
Effective Date: January 2026 | Owner: Human Resources & IT

1. Purpose
This policy governs the handling, storage, and access to employee personal records, payroll details, tax IDs, and HR files across the organization (~100 employees).

2. Access Permissions
Employee information can be accessed by authorised staff. Access permissions are managed by the IT department upon verbal or email request from a department manager. Periodic access recertification and automated offboarding revocation timelines are not specified.

3. Data Storage and Retention
Employee onboarding files, background check records, and performance evaluations are stored on shared company network drives and HR SaaS portals. No formal data retention or secure disposal schedule is defined for former employees.

4. Audit and Monitoring
Access logs on HR folders are not routinely reviewed, and internal audit verification procedures for employee record access have not been established.""",
    ),
    (
        "Financial_Transaction_Approval_Policy.pdf",
        """Financial Transaction Approval Policy
Effective Date: February 2026 | Owner: Finance Department

1. Purpose
To establish guidelines for vendor payments, expense reimbursements, and corporate wire transfers.

2. Payment Approvals and Thresholds
Department managers may approve routine vendor invoices and operational expenses without predefined monetary approval limits or dual sign-off thresholds. The Finance Coordinator processes approved payments in the banking portal every Friday.

3. Vendor Setup and Segregation of Duties
New vendor bank account details received via email are entered into the accounting system by the same Finance Coordinator who schedules and releases payments, with no independent bank callback verification.

4. Reconciliation and Audit Trail
Invoices are archived in a shared folder after payment completion; monthly ledger reconciliations and audit exception reviews are performed only when discrepancies are reported.""",
    ),
    (
        "Vendor_Management_Policy.pdf",
        """Vendor Management Policy
Effective Date: March 2026 | Owner: Procurement & Operations

1. Scope
Applies to all third-party software, cloud, payroll, and consulting vendors engaged by the company.

2. Vendor Onboarding and Security Due Diligence
New vendors require procurement sign-off and a signed Master Services Agreement prior to contract execution. Pre-onboarding security questionnaires, SOC 2 / ISO 27001 reviews, and Data Processing Addenda (DPA) are optional and left to project manager discretion.

3. Data Sharing and Sub-processors
Where necessary for service delivery, vendors may receive customer contact lists or employee records via email or SFTP without documented encryption standards or sub-processor disclosure.

4. Ongoing Oversight and Offboarding
Business owners may escalate service issues during contract renewal; annual vendor risk reassessments and post-termination data destruction audits are not documented.""",
    ),
    (
        "Information_Security_Policy.pdf",
        """Information Security Policy
Effective Date: January 2026 | Owner: IT Operations

1. Objective
To safeguard corporate laptops, cloud applications, customer records, and financial data from unauthorized disclosure or disruption.

2. Passwords, Encryption, and Retention
All company laptops require a password login. Employees are encouraged to install operating system updates when prompted. Multi-factor authentication (MFA) enforcement, full-disk encryption verification, and log retention timeframes are not specified.

3. Incident Response
Security incidents, phishing emails, or lost laptops must be reported promptly to IT support via email or chat. No severity classification, containment SLA, escalation matrix, or regulatory notification timeline is defined.

4. Backups and Audit Testing
Critical accounting files are backed up to cloud storage periodically by IT staff, but backup restoration testing and annual security control audits are not scheduled.""",
    ),
    (
        "Access_Control_Policy.pdf",
        """Access Control Policy
Effective Date: February 2026 | Owner: IT Security

1. Overview
This policy defines logical access rules for internal enterprise applications, CRM customer databases, and financial systems.

2. Provisioning and Privileged Access
New hires receive standard application accounts during onboarding based on their department. Shared administrative credentials are maintained by the IT team for emergency troubleshooting without individual accountability or session logging.

3. Remote Access and Authentication
Employees may connect to company cloud apps from home or personal mobile devices using their corporate email and password without VPN or device compliance checks.

4. Access Reviews and Exceptions
Temporary elevated privileges may be granted by IT staff upon chat request without expiration dates, quarterly privilege reviews, or formal audit evidence retention.""",
    ),
]


def ensure_sample_policy_pdfs(overwrite: bool = False) -> list[Path]:
    """Generate the 5 fictional enterprise policy PDFs in sample_documents/."""
    SAMPLE_DOCS_DIR.mkdir(parents=True, exist_ok=True)
    generated: list[Path] = []
    for filename, body in SAMPLE_POLICIES:
        target = SAMPLE_DOCS_DIR / filename
        if overwrite or not target.exists():
            doc = fitz.open()
            page = doc.new_page()
            page.insert_textbox(fitz.Rect(64, 64, 530, 750), body, fontsize=11)
            doc.save(target)
            doc.close()
        generated.append(target)
    return generated
