#!/usr/bin/env python3
"""
Dry-run email batch sending simulation.
No real emails sent - purely for testing batch logic.
"""

import random
import time
import sys

def generate_mock_emails(count=15):
    """Generate dummy email addresses in safe test domain."""
    return [f"user{i}@test.local" for i in range(1, count + 1)]

def simulate_send_batch(batch_num, recipients, subject, body):
    """Simulate sending one batch of emails."""
    
    # Artificial delay: 100-500ms
    delay = random.uniform(0.1, 0.5)
    time.sleep(delay)
    
    # 1 in 10 chance of simulated failure
    failed = random.random() < 0.1
    
    print(f"\n{'='*60}")
    print(f"[SIMULATED SEND]")
    print(f"Batch #{batch_num}")
    print(f"To: {', '.join(recipients)}")
    print(f"Subject: {subject}")
    print(f"Body: {body[:60]}...")
    print(f"Delay: {delay*1000:.0f}ms")
    
    if failed:
        print(f"Status: FAILED (timeout)")
        return False
    else:
        print(f"Status: SUCCESS")
        return True

def main():
    # Configuration
    BATCH_SIZE = random.randint(3, 5)
    MOCK_EMAILS = generate_mock_emails(15)
    SUBJECT = "Test Batch Email"
    BODY = "This is a simulated email for testing batch sending logic."
    
    print(f"[SIMULATION START]")
    print(f"Total recipients: {len(MOCK_EMAILS)}")
    print(f"Batch size: {BATCH_SIZE}")
    print(f"Domain: @test.local (safe, non-routable)")
    print(f"Real network calls: DISABLED")
    print(f"{'='*60}")
    
    # Split into batches
    batches = [MOCK_EMAILS[i:i+BATCH_SIZE] for i in range(0, len(MOCK_EMAILS), BATCH_SIZE)]
    
    # Stats
    total_batches = len(batches)
    successful_batches = 0
    failed_batches = 0
    total_emails_processed = 0
    
    # Process each batch
    for i, batch in enumerate(batches, 1):
        total_emails_processed += len(batch)
        success = simulate_send_batch(i, batch, SUBJECT, BODY)
        
        if success:
            successful_batches += 1
        else:
            failed_batches += 1
    
    # Summary
    print(f"\n{'='*60}")
    print(f"[SIMULATION SUMMARY]")
    print(f"{'='*60}")
    print(f"Total emails processed: {total_emails_processed}")
    print(f"Total batches: {total_batches}")
    print(f"Successful batches: {successful_batches}")
    print(f"Failed batches: {failed_batches}")
    print(f"Success rate: {successful_batches/total_batches*100:.1f}%")
    print(f"\n[NOTE] All output above is SIMULATED. No real emails sent.")

if __name__ == "__main__":
    main()